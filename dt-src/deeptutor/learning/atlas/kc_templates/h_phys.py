"""Per-KC parameterized STEM templates for ``h_phys``."""

from __future__ import annotations

from fractions import Fraction
import math
import random

from . import KcSpecFn, KcTemplateSpec, fmt_frac, kc_spec


def _hp_m1_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    scale = rng.choice([4, 5, 8, 10, 15, 20])
    s1, s2, disp = 3 * scale, 4 * scale, 5 * scale
    if unseen:
        solution_zh = rf"折返不抵消路程，路程为 {s2 + s1} m。终点在起点以西 {s2 - s1} m，所以位移为 −{s2 - s1} m。"
        return kc_spec(
            stem_zh=rf"测量车沿同一条直轨先向西走 {s2} m，再向东走 {s1} m。以东为正，全程路程和位移的代数值依次是多少？",
            correct_zh=rf"${s2 + s1}\,\mathrm{{m}},\ -{s2 - s1}\,\mathrm{{m}}$",
            distractors_zh=[
                rf"${s2 + s1}\,\mathrm{{m}},\ +{s2 - s1}\,\mathrm{{m}}$",
                rf"${s2 - s1}\,\mathrm{{m}},\ -{s2 - s1}\,\mathrm{{m}}$",
                rf"${s2 + s1}\,\mathrm{{m}},\ -{s2 + s1}\,\mathrm{{m}}$",
            ],
            explanation_zh=solution_zh,
            stem_en=rf"A survey trolley runs {s2} m west and then {s1} m east on one straight rail. With east positive, give the distance and the signed displacement, in that order.",
            correct_en=rf"${s2 + s1}\,\mathrm{{m}},\ -{s2 - s1}\,\mathrm{{m}}$",
            distractors_en=[
                rf"${s2 + s1}\,\mathrm{{m}},\ +{s2 - s1}\,\mathrm{{m}}$",
                rf"${s2 - s1}\,\mathrm{{m}},\ -{s2 - s1}\,\mathrm{{m}}$",
                rf"${s2 + s1}\,\mathrm{{m}},\ -{s2 + s1}\,\mathrm{{m}}$",
            ],
            explanation_en=rf"Both legs count towards the {s2 + s1} m of travel. The endpoint lies {s2 - s1} m west of the start, so displacement is −{s2 - s1} m.",
            misc_codes=(
                "hp_vector_sign_unassigned",
                "hp_disp_vs_dist_scalar_err",
                "sign_inversion",
            ),
            steps_zh=(
                "第1步，把向东定为正方向并标出两次运动。",
                "第2步，分别记录经过的长度和带符号的位置变化。",
                "第3步，核对终点相对出发点的方向与位移符号。" + solution_zh,
            ),
        )
    solution_zh = f"路程是轨迹总长 ${s1}+{s2}={s1 + s2}\\text{{ m}}$；位移大小是初末位置直线距离 $\\sqrt{{{s1}^2+{s2}^2}}={disp}\\text{{ m}}$。"
    return kc_spec(
        stem_zh=f"某人先向正东走 ${s1}\\text{{ m}}$，再向正北走 ${s2}\\text{{ m}}$，则他整个运动过程的路程与位移大小分别为：",
        stem_en=f"A hiker walks ${s1}\\text{{ m}}$ east then ${s2}\\text{{ m}}$ north. Distance traveled and displacement magnitude:",
        correct_zh=f"路程 ${s1 + s2}\\text{{ m}}$，位移 ${disp}\\text{{ m}}$",
        correct_en=f"Distance ${s1 + s2}\\text{{ m}}$, displacement ${disp}\\text{{ m}}$",
        distractors_zh=[
            f"路程 ${disp}\\text{{ m}}$，位移 ${s1 + s2}\\text{{ m}}$",
            f"路程 ${s1 + s2}\\text{{ m}}$，位移 ${s2 - s1}\\text{{ m}}$",
            f"路程 ${disp}\\text{{ m}}$，位移 ${disp}\\text{{ m}}$",
        ],
        distractors_en=[
            f"Distance ${disp}\\text{{ m}}$, displacement ${s1 + s2}\\text{{ m}}$",
            f"Distance ${s1 + s2}\\text{{ m}}$, displacement ${s2 - s1}\\text{{ m}}$",
            f"Distance ${disp}\\text{{ m}}$, displacement ${disp}\\text{{ m}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"Distance is path length ${s1 + s2}\\text{{ m}}$; displacement magnitude is $\\sqrt{{{s1}^2+{s2}^2}} = {disp}\\text{{ m}}$.",
        misc_codes=(
            "hp_disp_vs_dist_scalar_err",
            "hp_vector_sign_unassigned",
            "domain_boundary_omitted",
        ),
        steps_zh=(
            "第1步，画出两段互相垂直的行走路径。",
            "第2步，分别标出累计经过的轨迹与初末位置连线。",
            "第3步，用直角三角形求直线距离，再检查它与路程的大小关系。" + solution_zh,
        ),
    )


def _hp_m1_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    v0 = rng.choice([2, 4, 6])
    a = rng.choice([2, 3, 4])
    t = rng.choice([3, 4])
    x_val = float(Fraction(v0 * t) + Fraction(a * t * t, 2))
    if unseen:
        first = v0 * t + a * t * t / 2
        second = first + a * t * t
        solution_zh = rf"两段平均速度等于各段中点时刻的瞬时速度，相隔 {t} s，故 $a=({second}-{first})/{t}^2={a}\,\mathrm{{m/s^2}}$。"
        return kc_spec(
            stem_zh=rf"小车沿直线做匀加速运动，沿正东方向连续两段各用 {t} s，位移依次为 {first} m 和 {second} m，方向均向东。加速度大小是多少？",
            correct_zh=rf"${a}\,\mathrm{{m/s^2}}$",
            distractors_zh=[
                rf"${a * t}\,\mathrm{{m/s^2}}$",
                rf"${2 * a}\,\mathrm{{m/s^2}}$",
                rf"${a * t * t}\,\mathrm{{m/s^2}}$",
            ],
            explanation_zh=solution_zh,
            stem_en=rf"A trolley speeds up uniformly along a straight track to the east. In two consecutive intervals of {t} s each, it travels {first} m and {second} m east respectively. What is the magnitude of its acceleration?",
            correct_en=rf"${a}\,\mathrm{{m/s^2}}$",
            distractors_en=[
                rf"${a * t}\,\mathrm{{m/s^2}}$",
                rf"${2 * a}\,\mathrm{{m/s^2}}$",
                rf"${a * t * t}\,\mathrm{{m/s^2}}$",
            ],
            explanation_en=rf"Each mean speed equals the speed at the midpoint of its interval. The midpoints are {t} s apart, giving $a=({second}-{first})/{t}^2={a}\,\mathrm{{m/s^2}}$.",
            misc_codes=(
                "hp_kinematics_avg_v_err",
                "formula_misapplied",
                "hp_derived_unit_decomp_err",
            ),
            steps_zh=(
                "第1步，分别求两段的平均速度。",
                "第2步，在时间轴上标出各自的中点时刻。",
                "第3步，用这两个时刻的速度变化量除以时间差。" + solution_zh,
            ),
        )
    solution_zh = f"由位移公式 $x = v_0 t + \\frac{{1}}{{2}}at^2 = {v0}\\times {t} + \\frac{{1}}{{2}}\\times {a}\\times {t}^2 = {x_val:g}\\text{{ m}}$。"
    return kc_spec(
        stem_zh=f"以初速度方向为正。质点以初速度 $v_0 = {v0}\\text{{ m/s}}$ 做匀加速直线运动，加速度 $a = {a}\\text{{ m/s}}^2$，前 $t = {t}\\text{{ s}}$ 内的位移为：",
        stem_en=f"Take the initial direction as positive. A particle starts at $v_0={v0}\\text{{ m/s}}$ with constant acceleration $a={a}\\text{{ m/s}}^2$. Displacement in $t={t}\\text{{ s}}$:",
        correct_zh=f"${x_val:g}\\text{{ m}}$",
        correct_en=f"${x_val:g}\\text{{ m}}$",
        distractors_zh=[
            f"${v0 * t + a * t * t}\\text{{ m}}$",
            f"${v0 * t}\\text{{ m}}$",
            f"${v0 * t + a * t}\\text{{ m}}$",
        ],
        distractors_en=[
            f"${v0 * t + a * t * t}\\text{{ m}}$",
            f"${v0 * t}\\text{{ m}}$",
            f"${v0 * t + a * t}\\text{{ m}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"$x = v_0 t + \\frac{{1}}{{2}}at^2 = {v0}({t}) + \\frac{{1}}{{2}}({a})({t}^2) = {x_val:g}\\text{{ m}}$.",
        misc_codes=(
            "hp_kinematics_avg_v_err",
            "domain_boundary_omitted",
            "hp_derived_unit_decomp_err",
        ),
        steps_zh=(
            "第1步，以初速度方向为正，先求末速度。",
            "第2步，将运动图像分成一个矩形和一个三角形。",
            "第3步，用图像面积核对平均速度乘以时间的结果。" + solution_zh,
        ),
    )


def _hp_m1_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    v0 = rng.choice([12, 16, 20])
    a = rng.choice([2, 4])
    t_stop = v0 // a
    t_query = t_stop + rng.choice([2, 3])
    dist = v0 * v0 // (2 * a)
    overshoot = v0 * t_query - a * t_query * t_query // 2
    if unseen:
        react = t_query - t_stop
        solution_zh = rf"先匀速行驶 {v0 * react} m。制动段平均速度为 {v0 // 2} m/s，持续 {t_stop} s；两段合计 {dist + v0 * react} m。"
        return kc_spec(
            stem_zh=rf"巡检车以 {v0} m/s 匀速直行，收到制动信号后延迟 {react} s 才开始以 {a} m/s² 的加速度大小匀减速至停。自收到信号起，至少要留多少停车距离？",
            correct_zh=rf"{dist + v0 * react} m",
            distractors_zh=[
                rf"{dist} m",
                rf"{dist * 2 + v0 * react} m",
                rf"{dist + v0 * react // 2} m",
            ],
            explanation_zh=solution_zh,
            stem_en=rf"A rover coasts at {v0} m/s for {react} s after a stop signal, then slows uniformly at {a} m/s² to rest. How much straight track is needed from the signal to the stop?",
            correct_en=rf"{dist + v0 * react} m",
            distractors_en=[
                rf"{dist} m",
                rf"{dist * 2 + v0 * react} m",
                rf"{dist + v0 * react // 2} m",
            ],
            explanation_en=rf"Coasting takes {v0 * react} m. The mean speed during braking is {v0 // 2} m/s for {t_stop} s. The total is {dist + v0 * react} m.",
            misc_codes=("domain_boundary_omitted", "hp_kinematics_avg_v_err", "formula_misapplied"),
            steps_zh=(
                "第1步，区分收到信号和真正开始制动两个时刻。",
                "第2步，求两时刻间的滑行距离，再画出制动阶段速度图像。",
                "第3步，将两段距离相加，并用末速为零检查停车条件。" + solution_zh,
            ),
        )
    solution_zh = f"先判刹车停下时间 $t_{{\\text{{停}}}} = \\frac{{v_0}}{{a}} = {t_stop}\\text{{ s}} < {t_query}\\text{{ s}}$，故位移等于总刹车距离 $\\frac{{v_0^2}}{{2a}} = {dist}\\text{{ m}}$。停车后速度为零，整段时间的平均速度为 $\\bar v={dist}/{t_query}={fmt_frac(Fraction(dist, t_query))}\\text{{ m/s}}$。"
    return kc_spec(
        stem_zh=f"汽车以 $v_0 = {v0}\\text{{ m/s}}$ 刹车做匀减速直线运动，加速度大小为 $a = {a}\\text{{ m/s}}^2$，停车后保持静止。以初速度方向为正。从开始刹车算起，$t = {t_query}\\text{{ s}}$ 内汽车的位移和这整段时间的平均速度分别为：",
        stem_en=f"A car brakes from $v_0={v0}\\text{{ m/s}}$ at deceleration $a={a}\\text{{ m/s}}^2$ until it stops and remains at rest. Take the initial direction as positive. Find displacement and mean velocity over the whole interval $t={t_query}\\text{{ s}}$:",
        correct_zh=f"${dist}\\text{{ m}}$, ${fmt_frac(Fraction(dist, t_query))}\\text{{ m/s}}$",
        correct_en=f"${dist}\\text{{ m}}$, ${fmt_frac(Fraction(dist, t_query))}\\text{{ m/s}}$",
        distractors_zh=[
            f"${overshoot}\\text{{ m}}$, ${fmt_frac(Fraction(overshoot, t_query))}\\text{{ m/s}}$",
            f"${v0 * t_query}\\text{{ m}}$, ${fmt_frac(Fraction(v0 * t_query, t_query))}\\text{{ m/s}}$",
            f"${dist}\\text{{ m}}$, ${v0 // 2}\\text{{ m/s}}$",
        ],
        distractors_en=[
            f"${overshoot}\\text{{ m}}$, ${fmt_frac(Fraction(overshoot, t_query))}\\text{{ m/s}}$",
            f"${v0 * t_query}\\text{{ m}}$, ${fmt_frac(Fraction(v0 * t_query, t_query))}\\text{{ m/s}}$",
            f"${dist}\\text{{ m}}$, ${v0 // 2}\\text{{ m/s}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"Stopping time $t_s = v_0/a = {t_stop}\\text{{ s}} < {t_query}\\text{{ s}}$, so displacement is $v_0^2/(2a) = {dist}\\text{{ m}}$. The car then rests. For the entire interval the mean is $\\bar v={dist}/{t_query}={fmt_frac(Fraction(dist, t_query))}\\text{{ m/s}}$.",
        misc_codes=(
            "hp_brake_stop_overshoot",
            "domain_boundary_omitted",
            "hp_kinematics_avg_v_err",
        ),
        steps_zh=(
            "第1步，选取刹车初速度方向为正，在时间轴上标出车速降至零的时刻。",
            "第2步，画出从开始制动到指定时刻的速度图像并求有向面积。",
            "第3步，计算指定时段的平均速度，核对分母对应的时长。" + solution_zh,
        ),
    )


def _hp_m1_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    t = rng.choice([3, 4, 5])
    h = 5 * t * t
    if unseen:
        solution_zh = rf"最后一秒初、末速率为 {10 * (t - 1)} m/s 与 {10 * t} m/s。平均速率乘 1 s 得 {10 * t - 5} m，并非全程总高度。"
        return kc_spec(
            stem_zh=rf"小球由静止自由下落，{t} s 末触地，取 $g=10\,\mathrm{{m/s^2}}$。仅最后 1 s 内下落多少米？",
            correct_zh=rf"{10 * t - 5} m",
            distractors_zh=[rf"{h} m", rf"{10 * t} m", r"5 m"],
            explanation_zh=solution_zh,
            stem_en=rf"A ball in free fall from rest lands after {t} s. Take $g=10\,\mathrm{{m/s^2}}$. How far does it fall during the last second alone?",
            correct_en=rf"{10 * t - 5} m",
            distractors_en=[rf"{h} m", rf"{10 * t} m", r"5 m"],
            explanation_en=rf"The speeds at the ends of this interval are {10 * (t - 1)} and {10 * t} m/s. The mean times one second gives {10 * t - 5} m.",
            misc_codes=("domain_boundary_omitted", "hp_kinematics_avg_v_err", "formula_misapplied"),
            steps_zh=(
                "第1步，确定最后一秒的起止时刻。",
                "第2步，用两个时刻的累计下落高度作差。",
                "第3步，用这一秒内的平均速率核对，留意这段的初速。" + solution_zh,
            ),
        )
    solution_zh = f"自由落体满足 $h = \\frac{{1}}{{2}}gt^2 = 5\\times {t}^2 = {h}\\text{{ m}}$，$v = gt = {10 * t}\\text{{ m/s}}$。"
    return kc_spec(
        stem_zh=f"物体从高处由静止开始做自由落体运动（$g = 10\\text{{ m/s}}^2$），经过 ${t}\\text{{ s}}$ 落地，则下落高度与刚触地时的速率分别为：",
        stem_en=f"An object falls freely from rest ($g=10\\text{{ m/s}}^2$) and lands in ${t}\\text{{ s}}$. Drop height and impact speed:",
        correct_zh=f"${h}\\text{{ m}}$，${10 * t}\\text{{ m/s}}$",
        correct_en=f"${h}\\text{{ m}}$, ${10 * t}\\text{{ m/s}}$",
        distractors_zh=[
            f"${2 * h}\\text{{ m}}$，${10 * t}\\text{{ m/s}}$",
            f"${h}\\text{{ m}}$，${5 * t}\\text{{ m/s}}$",
            f"${10 * t}\\text{{ m}}$，${h}\\text{{ m/s}}$",
        ],
        distractors_en=[
            f"${2 * h}\\text{{ m}}$, ${10 * t}\\text{{ m/s}}$",
            f"${h}\\text{{ m}}$, ${5 * t}\\text{{ m/s}}$",
            f"${10 * t}\\text{{ m}}$, ${h}\\text{{ m/s}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"$h = \\frac{{1}}{{2}}gt^2 = {h}\\text{{ m}}$ and $v = gt = {10 * t}\\text{{ m/s}}$.",
        misc_codes=("formula_misapplied", "hp_kinematics_avg_v_err", "hp_derived_unit_decomp_err"),
        steps_zh=(
            "第1步，将下落方向规定为正，从静止出发。",
            "第2步，先求触地前一瞬的速率，再求全程平均速率。",
            "第3步，由平均速率求高度，检查两个结果的单位。" + solution_zh,
        ),
    )


def _hp_m1_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    v0 = rng.choice([2, 4])
    v1 = rng.choice([8, 10])
    t = rng.choice([4, 6])
    area = (v0 + v1) * t // 2
    if unseen:
        # Cross v=0 at time t. One run has unequal triangular lobes.
        right_time = t if v0 == 2 else 3 * t // 2
        end_speed = v1 * right_time // t
        duration = t + right_time
        left_area = v1 * t / 2
        right_area = end_speed * right_time / 2
        displacement = left_area - right_area
        distance = left_area + right_area
        solution_zh = rf"第 {t} s 末速度过零。轴线上、下两块三角形面积大小分别为 {left_area:g} m 和 {right_area:g} m。位移为两者之差 {displacement:g} m，路程为两者之和 {distance:g} m。"
        return kc_spec(
            stem_zh=rf"传感器记录的直线运动速度随时间线性变化，给定直线运动的正方向，初速度为 +{v1} m/s，{duration} s 后为 −{end_speed} m/s。此段位移和路程依次是多少？",
            correct_zh=rf"{displacement:g} m，{distance:g} m",
            distractors_zh=[
                r"0 m，0 m",
                rf"{distance:g} m，{distance:g} m",
                rf"{displacement:g} m，{2 * distance:g} m",
            ],
            explanation_zh=solution_zh,
            stem_en=rf"A sensor records one-dimensional velocity changing linearly from +{v1} m/s to −{end_speed} m/s over {duration} s. Give the displacement followed by the distance.",
            correct_en=rf"{displacement:g} m, {distance:g} m",
            distractors_en=[
                r"0 m, 0 m",
                rf"{distance:g} m, {distance:g} m",
                rf"{displacement:g} m, {2 * distance:g} m",
            ],
            explanation_en=rf"Velocity crosses zero at {t} s. The two triangles have unsigned areas {left_area:g} m and {right_area:g} m. Their difference is the displacement {displacement:g} m and their sum is the distance {distance:g} m.",
            misc_codes=(
                "hp_disp_vs_dist_scalar_err",
                "hp_vector_sign_unassigned",
                "hp_xt_vt_slope_area_mix",
            ),
            steps_zh=(
                "第1步，画出初末速度分别在横轴两侧的直线段。",
                "第2步，求速度变号的时刻，分段记录两块面积。",
                "第3步，区分有向位置变化和实际经过的长度。" + solution_zh,
            ),
        )
    solution_zh = f"$v\\text{{-}}t$ 图线与横轴围成的梯形面积为位移 $\\frac{{({v0}+{v1})\\times {t}}}{{2}}={area}\\text{{ m}}$，斜率为加速度 $\\frac{{{v1}-{v0}}}{{{t}}}={fmt_frac(Fraction(v1 - v0, t))}\\text{{ m/s}}^2$。"
    return kc_spec(
        stem_zh=f"某质点运动的 $v\\text{{-}}t$ 图像是一条倾斜直线，在 $t=0$ 时 $v={v0}\\text{{ m/s}}$，在 $t={t}\\text{{ s}}$ 时 $v={v1}\\text{{ m/s}}$，则 $0\\sim {t}\\text{{ s}}$ 内的位移与加速度分别是：",
        stem_en=f"A velocity-time graph (time in seconds) is linear from $v(0)={v0}\\text{{ m/s}}$ to $v({t})={v1}\\text{{ m/s}}$. Find displacement and acceleration:",
        correct_zh=f"${area}\\text{{ m}}$，${fmt_frac(Fraction(v1 - v0, t))}\\text{{ m/s}}^2$",
        correct_en=f"${area}\\text{{ m}}$, ${fmt_frac(Fraction(v1 - v0, t))}\\text{{ m/s}}^2$",
        distractors_zh=[
            f"${v1 * t}\\text{{ m}}$，${fmt_frac(Fraction(v1 - v0, t))}\\text{{ m/s}}^2$",
            f"${area}\\text{{ m}}$，${fmt_frac(Fraction(v1 + v0, t))}\\text{{ m/s}}^2$",
            f"${(v1 - v0) * t // 2}\\text{{ m}}$，${fmt_frac(Fraction(v1, t))}\\text{{ m/s}}^2$",
        ],
        distractors_en=[
            f"${v1 * t}\\text{{ m}}$, ${fmt_frac(Fraction(v1 - v0, t))}\\text{{ m/s}}^2$",
            f"${area}\\text{{ m}}$, ${fmt_frac(Fraction(v1 + v0, t))}\\text{{ m/s}}^2$",
            f"${(v1 - v0) * t // 2}\\text{{ m}}$, ${fmt_frac(Fraction(v1, t))}\\text{{ m/s}}^2$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"Trapezoid area under $v$-$t$ gives displacement ${area}\\text{{ m}}$; slope gives acceleration ${fmt_frac(Fraction(v1 - v0, t))}\\text{{ m/s}}^2$.",
        misc_codes=(
            "hp_kinematics_avg_v_err",
            "hp_vector_sign_unassigned",
            "hp_xt_vt_slope_area_mix",
        ),
        steps_zh=(
            "第1步，在图上标出直线段的两个端点。",
            "第2步，由速度随时间的变化计算加速度，留意斜率符号。",
            "第3步，求图线与横轴围成的有向面积，核对位移单位。" + solution_zh,
        ),
    )


def _hp_m2_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    k_val = rng.choice([200, 400, 500])
    dx_cm = rng.choice([3, 5])
    f_val = int(round(k_val * dx_cm / 100.0))
    if unseen:
        natural = 12 + dx_cm
        solution_zh = rf"两次形变量等大反向。原长 {natural} cm，单侧形变量 {dx_cm} cm。换成米再用力除以形变量，得 {k_val} N/m。"
        return kc_spec(
            stem_zh=rf"同一轻质弹簧在拉伸和压缩时都满足胡克定律，受 {f_val} N 拉力时长 {natural + dx_cm} cm，改受同样大小的轴向压力时长 12 cm，压缩时不弯曲。劲度系数是多少？",
            correct_zh=rf"{k_val} N/m",
            distractors_zh=[rf"{k_val // 2} N/m", rf"{2 * k_val} N/m", rf"{k_val / 100:g} N/m"],
            explanation_zh=solution_zh,
            stem_en=rf"A light spring obeying the same linear law in tension and compression is {natural + dx_cm} cm long in tension under {f_val} N and 12 cm long under the same compressive force. It does not buckle. Find its stiffness.",
            correct_en=rf"{k_val} N/m",
            distractors_en=[rf"{k_val // 2} N/m", rf"{2 * k_val} N/m", rf"{k_val / 100:g} N/m"],
            explanation_en=rf"Equal opposite loads place the natural length midway at {natural} cm. A {dx_cm} cm change under {f_val} N gives {k_val} N/m after converting to metres.",
            misc_codes=("hp_hooke_x_len_swap", "formula_misapplied", "hp_derived_unit_decomp_err"),
            steps_zh=(
                "第1步，用正负号区分拉伸与压缩。",
                "第2步，比较两次总长之差与单次形变量大小。",
                "第3步，以米为单位计算力随长度变化的斜率。" + solution_zh,
            ),
        )
    solution_zh = f"先换算单位 $\\Delta x = {dx_cm / 100:g}\\text{{ m}}$，由胡克定律 $F = k\\Delta x = {k_val}\\times {dx_cm / 100:g} = {f_val}\\text{{ N}}$。"
    return kc_spec(
        stem_zh=f"轻质弹簧劲度系数 $k = {k_val}\\text{{ N/m}}$，在胡克定律适用范围内被拉长 $\\Delta x = {dx_cm}\\text{{ cm}}$，弹簧产生的弹力大小为：",
        stem_en=f"A linear spring with $k = {k_val}\\text{{ N/m}}$ is stretched within its elastic limit by $\\Delta x = {dx_cm}\\text{{ cm}}$. Restoring force magnitude:",
        correct_zh=f"${f_val}\\text{{ N}}$",
        correct_en=f"${f_val}\\text{{ N}}$",
        distractors_zh=[
            f"${k_val * dx_cm}\\text{{ N}}$",
            f"${f_val * 10}\\text{{ N}}$",
            f"${fmt_frac(Fraction(k_val, dx_cm))}\\text{{ N}}$",
        ],
        distractors_en=[
            f"${k_val * dx_cm}\\text{{ N}}$",
            f"${f_val * 10}\\text{{ N}}$",
            f"${fmt_frac(Fraction(k_val, dx_cm))}\\text{{ N}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"Convert $\\Delta x = {dx_cm / 100:g}\\text{{ m}}$; Hooke's law gives $F = k\\Delta x = {f_val}\\text{{ N}}$.",
        misc_codes=(
            "hp_derived_unit_decomp_err",
            "formula_misapplied",
            "hp_dim_homogeneity_exp_err",
        ),
        steps_zh=(
            "第1步，核对所给长度是形变量还是弹簧总长。",
            "第2步，根据劲度系数的单位统一长度单位。",
            "第3步，从力与形变量的线性关系求弹力大小。" + solution_zh,
        ),
    )


def _hp_m2_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    f1 = rng.choice([3, 5, 7])
    f2 = rng.choice([8, 12, 16])
    if unseen:
        sum_sq = f1 * f1 + f2 * f2
        solution_zh = rf"沿两个拉力的方向分别列平衡，第三力的两个分量要分别抵消原力，所以 $F=\sqrt{{{f1}^2+{f2}^2}}\,\mathrm{{N}}=\sqrt{{{sum_sq}}}\,\mathrm{{N}}$。"
        return kc_spec(
            stem_zh=rf"一个可视为质点的轻环只受到相互垂直的 {f1} N 和 {f2} N 两个拉力。只加一个力使其平衡，所加力大小应为多少？",
            correct_zh=rf"$\sqrt{{{sum_sq}}}\,\mathrm{{N}}$",
            distractors_zh=[
                rf"{f2 + f1} N",
                rf"{f2 - f1} N",
                rf"$\sqrt{{{f2 * f2 - f1 * f1}}}\,\mathrm{{N}}$",
            ],
            explanation_zh=solution_zh,
            stem_en=rf"A point-like ring is acted on only by two perpendicular forces of {f1} N and {f2} N. What magnitude must a single additional force have to balance them?",
            correct_en=rf"$\sqrt{{{sum_sq}}}\,\mathrm{{N}}$",
            distractors_en=[
                rf"{f2 + f1} N",
                rf"{f2 - f1} N",
                rf"$\sqrt{{{f2 * f2 - f1 * f1}}}\,\mathrm{{N}}$",
            ],
            explanation_en=rf"Resolve along the two pulls. The balancing force cancels both components, so its magnitude is $\sqrt{{{f1}^2+{f2}^2}}\,\mathrm{{N}}$.",
            misc_codes=(
                "hp_force_parallelogram_err",
                "hp_vector_sign_unassigned",
                "hp_fbd_missing_force",
            ),
            steps_zh=(
                "第1步，将轻环视为质点，在两个相互垂直的拉力方向上建轴。",
                "第2步，分别求第三力在两个方向上的分量。",
                "第3步，合成这两个分量，并与原来两力的合力核对。" + solution_zh,
            ),
        )
    solution_zh = f"共点二力合力范围满足 $|F_1 - F_2| \\le F \\le F_1 + F_2$，即 ${f2 - f1}\\text{{ N}} \\le F \\le {f1 + f2}\\text{{ N}}$。"
    return kc_spec(
        stem_zh=f"大小分别为 $F_1 = {f1}\\text{{ N}}$ 和 $F_2 = {f2}\\text{{ N}}$ 的两个共点力的夹角可在零至平角间任取，其合力大小 $F$ 的取值范围是：",
        stem_en=f"Two concurrent forces have magnitudes $F_1={f1}\\text{{ N}}$ and $F_2={f2}\\text{{ N}}$. Allow any angle between them from zero to a straight angle. Range of resultant magnitude $F$:",
        correct_zh=f"${f2 - f1}\\text{{ N}} \\le F \\le {f1 + f2}\\text{{ N}}$",
        correct_en=f"${f2 - f1}\\text{{ N}} \\le F \\le {f1 + f2}\\text{{ N}}$",
        distractors_zh=[
            f"$0 \\le F \\le {f1 + f2}\\text{{ N}}$",
            f"${f1}\\text{{ N}} \\le F \\le {f2}\\text{{ N}}$",
            f"${f2 - f1}\\text{{ N}} \\le F \\le {f2}\\text{{ N}}$",
        ],
        distractors_en=[
            f"$0 \\le F \\le {f1 + f2}\\text{{ N}}$",
            f"${f1}\\text{{ N}} \\le F \\le {f2}\\text{{ N}}$",
            f"${f2 - f1}\\text{{ N}} \\le F \\le {f2}\\text{{ N}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"Resultant lies between $|F_1-F_2|={f2 - f1}\\text{{ N}}$ and $F_1+F_2={f1 + f2}\\text{{ N}}$.",
        misc_codes=("domain_boundary_omitted", "hp_force_parallelogram_err", "formula_misapplied"),
        steps_zh=(
            "第1步，把两个力首尾相接，让夹角从零变化到平角。",
            "第2步，考察两力同向和反向共线时的两个端点。",
            "第3步，检查这两个端点能否取到。" + solution_zh,
        ),
    )


def _hp_m2_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    m = rng.choice([4, 5, 6])
    f_max = 3 * m
    pull = f_max + rng.choice([-2, -3, 0, 1, 3])
    if unseen:
        solution_zh = rf"相对桌面向右滑，滑动摩擦力向左，大小 $0.3mg={f_max}\,\mathrm{{N}}$。推力也向左，二者之和给出水平合力的大小。"
        return kc_spec(
            stem_zh=rf"质量 {m} kg 的物块正向右滑过水平桌面，动摩擦因数为 0.3。此刻另受 {pull} N 水平向左推力，取 $g=10\,\mathrm{{m/s^2}}$。桌面对物块的摩擦力是多少？",
            correct_zh=rf"{f_max} N，向左",
            distractors_zh=[
                rf"{f_max} N，向右",
                rf"{pull} N，向右" if pull != f_max else "已在滑动，所以摩擦力为零",
                rf"{f_max + pull} N，向左",
            ],
            explanation_zh=solution_zh,
            stem_en=rf"A {m} kg block slides right on a level table with kinetic friction coefficient 0.3. A {pull} N push acts to the left. For $g=10\,\mathrm{{m/s^2}}$, find the friction on the block.",
            correct_en=rf"{f_max} N left",
            distractors_en=[
                rf"{f_max} N right",
                rf"{pull} N right"
                if pull != f_max
                else "No friction once the block starts sliding",
                rf"{f_max + pull} N left",
            ],
            explanation_en=rf"Rightward slip gives leftward kinetic friction $0.3mg={f_max}\,\mathrm{{N}}$. Adding the push gives the net horizontal force.",
            misc_codes=(
                "hp_fric_dir_vs_motion_dir",
                "hp_static_vs_kinetic_fric",
                "hp_fbd_missing_force",
            ),
            steps_zh=(
                "第1步，先找出物块相对桌面的滑动方向。",
                "第2步，确认推力是否改变正压力，判断适用哪一种摩擦。",
                "第3步，区分桌面对物块的摩擦力和物块受到的水平合力。" + solution_zh,
            ),
        )
    friction = min(f_max, pull)
    if pull < f_max:
        mode = "拉力小于上限，物块静止，实际静摩擦力平衡拉力"
        state = "The pull is below the limit. Static friction balances it"
    elif pull == f_max:
        mode = "拉力恰好达到上限，物块处于临界静止状态"
        state = "The pull is at the static limit, just before sliding"
    else:
        mode = "拉力超过上限，开始滑动后摩擦力按动摩擦因数计算"
        state = "The pull exceeds the limit, so the block slides with kinetic friction"
    other = f_max if pull < f_max else (pull if pull > f_max else 0)
    solution_zh = f"最大静摩擦力 $f_{{\\max}} = \\mu mg = 0.3\\times {m}\\times 10 = {f_max}\\text{{ N}}$。{mode}，摩擦力大小为 ${friction}\\text{{ N}}$。"
    return kc_spec(
        stem_zh=f"质量为 ${m}\\text{{ kg}}$ 的物块原来静止在水平地面上（$\\mu = 0.3, g = 10\\text{{ m/s}}^2$，最大静摩擦力等于滑动摩擦力）。用 ${pull}\\text{{ N}}$ 恒定水平拉力拉物块，忽略其余水平作用，摩擦力大小为：",
        stem_en=f"A ${m}\\text{{ kg}}$ block rests on a level floor ($\\mu_s=\\mu_k=0.3, g=10\\text{{ m/s}}^2$). The only horizontal forces are friction and a constant pull. A horizontal pull of ${pull}\\text{{ N}}$ yields friction:",
        correct_zh=f"${friction}\\text{{ N}}$",
        correct_en=f"${friction}\\text{{ N}}$",
        distractors_zh=[
            f"${other}\\text{{ N}}$",
            f"${abs(f_max - pull) if pull != f_max else 2 * f_max}\\text{{ N}}$",
            f"${10 * m}\\text{{ N}}$",
        ],
        distractors_en=[
            f"${other}\\text{{ N}}$",
            f"${abs(f_max - pull) if pull != f_max else 2 * f_max}\\text{{ N}}$",
            f"${10 * m}\\text{{ N}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"Max static friction $\\mu mg = {f_max}\\text{{ N}}$. {state}. The friction magnitude is ${friction}\\text{{ N}}$.",
        misc_codes=("hp_static_vs_kinetic_fric", "hp_fbd_missing_force", "formula_misapplied"),
        steps_zh=(
            "第1步，找出水平方向待平衡的力。",
            "第2步，由支持力和摩擦因数求临界值。",
            "第3步，比较拉力与临界值，区分未动、恰到极限和已开始滑动。" + solution_zh,
        ),
    )


def _hp_m2_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    m = rng.choice([2, 4, 5])
    if unseen:
        solution_zh = rf"箱子垂直斜面方向的加速度为零，支持力大小为 $mg\cos30^\circ={5 * m}\sqrt{{3}}\,\mathrm{{N}}$。压力与支持力分别作用在斜面和箱子上，大小相等，不能相加作为压力。"
        return kc_spec(
            stem_zh=rf"一只 {m} kg 箱子只受重力和支持力，紧贴固定光滑斜面下滑，斜面与水平面夹角为 $30^\circ$，取 $g=10\,\mathrm{{m/s^2}}$。箱子对斜面的压力大小是多少？",
            correct_zh=rf"${5 * m}\sqrt{{3}}\,\mathrm{{N}}$",
            distractors_zh=[
                rf"${5 * m}\,\mathrm{{N}}$",
                rf"${10 * m}\,\mathrm{{N}}$",
                rf"${10 * m}\sqrt{{3}}\,\mathrm{{N}}$",
            ],
            explanation_zh=solution_zh,
            stem_en=rf"Under only gravity and the normal force, a {m} kg crate slides down a fixed frictionless ramp inclined at $30^\circ$ to the horizontal. Take $g=10\,\mathrm{{m/s^2}}$. What normal force does the crate exert on the ramp?",
            correct_en=rf"${5 * m}\sqrt{{3}}\,\mathrm{{N}}$",
            distractors_en=[
                rf"${5 * m}\,\mathrm{{N}}$",
                rf"${10 * m}\,\mathrm{{N}}$",
                rf"${10 * m}\sqrt{{3}}\,\mathrm{{N}}$",
            ],
            explanation_en=rf"The normal acceleration is zero. Each third-law partner has magnitude $mg\cos30^\circ={5 * m}\sqrt{{3}}\,\mathrm{{N}}$. The forces act on different bodies.",
            misc_codes=(
                "hp_incline_sin_cos_swap",
                "hp_normal_force_dir_err",
                "hp_newton_action_pair",
            ),
            steps_zh=(
                "第1步，只对箱子列垂直于斜面的受力关系。",
                "第2步，利用斜面固定且箱子未脱离的约束求支持力。",
                "第3步，再找出它的反作用力，核对施力物体和受力物体。" + solution_zh,
            ),
        )
    solution_zh = f"几何角对应关系：斜面倾角 $\\theta$ 等于重力与斜面内法线的夹角，故沿斜面分力为 ${m}g\\sin\\theta$，垂直斜面向内的重力分量为 ${m}g\\cos\\theta$。"
    return kc_spec(
        stem_zh=f"质量为 $m = {m}\\text{{ kg}}$ 的物块放在与水平面夹角为 $\\theta$ 的光滑斜面上（锐角可变），将重力正交分解为沿斜面和垂直斜面两个分力，其中沿斜面向下的分力大小的通式（$g$ 取国际单位制数值，结果以 N 计）为：",
        stem_en=f"A ${m}\\text{{ kg}}$ block is on a smooth incline making a variable acute angle $\\theta$ with the horizontal. General expression for the downslope component of weight in N (use the SI value of $g$):",
        correct_zh=f"${m}g\\sin\\theta$",
        correct_en=f"${m}g\\sin\\theta$",
        distractors_zh=[f"${m}g\\cos\\theta$", f"${m}g\\tan\\theta$", f"${m}g$"],
        distractors_en=[f"${m}g\\cos\\theta$", f"${m}g\\tan\\theta$", f"${m}g$"],
        explanation_zh=solution_zh,
        explanation_en=f"The angle between gravity and the inward surface normal is $\\theta$, giving ${m}g\\sin\\theta$ along the incline.",
        misc_codes=("hp_incline_sin_cos_swap", "formula_misapplied", "hp_fbd_missing_force"),
        steps_zh=(
            "第1步，画出重力并标出朝向斜面内部的法线方向。",
            "第2步，将重力投影到斜面方向。",
            "第3步，让斜面逐渐靠近水平，检验沿面分量的极限。" + solution_zh,
        ),
    )


def _hp_m2_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        weight = rng.choice([6, 10, 14])
        solution_zh = rf"外加力沿切线，沿绳方向只有重力分量和张力。忽略加速度，张力为 $G\cos60^\circ={weight // 2}\,\mathrm{{N}}$。"
        return kc_spec(
            stem_zh=rf"重 {weight} N 的小球由轻绳悬挂。用始终垂直于绳的切向力缓慢拉起（忽略加速度），绳与竖直方向夹角增至 $60^\circ$ 时绳张力多大？",
            correct_zh=rf"{weight // 2} N",
            distractors_zh=[
                rf"{weight * 2} N",
                rf"{weight} N",
                rf"${weight // 2}\sqrt{{3}}\,\mathrm{{N}}$",
            ],
            explanation_zh=solution_zh,
            stem_en=rf"A {weight} N bob is raised quasistatically by a force always perpendicular to its string. Find the tension when the string makes $60^\circ$ with the vertical.",
            correct_en=rf"{weight // 2} N",
            distractors_en=[
                rf"{weight * 2} N",
                rf"{weight} N",
                rf"${weight // 2}\sqrt{{3}}\,\mathrm{{N}}$",
            ],
            explanation_en=rf"The pull has no radial component. Neglecting acceleration, the tension balances $G\cos60^\circ={weight // 2}\,\mathrm{{N}}$.",
            misc_codes=("hp_dynamic_eq_tri_err", "hp_fbd_missing_force", "hp_incline_sin_cos_swap"),
            steps_zh=(
                "第1步，画出张力、重力和始终沿切线的外力。",
                "第2步，比较外力在沿绳方向和水平方向的分量。",
                "第3步，在沿绳方向检查哪些力参与平衡。" + solution_zh,
            ),
        )
    solution_zh = "动态平衡分解：$F = G\\tan\\theta$、$T = \\frac{G}{\\cos\\theta}$，当 $\\theta\\in(0^\\circ,60^\\circ)$ 增大时，两者均单调增大。"
    return kc_spec(
        stem_zh="重为 $G$ 的小球用细绳悬于 $O$ 点，用始终水平向右的力 $F$ 缓慢拉起小球（各位置均按平衡处理），使细绳与竖直方向夹角 $\\theta$ 从 $0^\\circ$ 逐渐增大到 $60^\\circ$。此过程中 $F$ 与绳拉力 $T$ 的变化是：",
        stem_en="A bob of weight $G$ on a cord is pulled quasistatically by a rightward horizontal force $F$ from $\\theta=0^\\circ$ to $60^\\circ$, measured from the vertical. How do $F$ and tension $T$ change?",
        correct_zh="$F$ 增大，$T$ 也增大",
        correct_en="Both $F$ and $T$ increase",
        distractors_zh=["$F$ 增大，$T$ 减小", "$F$ 减小，$T$ 增大", "$F$ 与 $T$ 均先增后减"],
        distractors_en=[
            "$F$ increases, $T$ decreases",
            "$F$ decreases, $T$ increases",
            "Both rise then fall",
        ],
        explanation_zh=solution_zh,
        explanation_en="Static equilibrium gives $F = G\\tan\\theta$ and $T = G/\\cos\\theta$, both increasing with $\\theta$.",
        misc_codes=("hp_dynamic_eq_tri_err", "hp_force_parallelogram_err", "hp_fbd_missing_force"),
        steps_zh=(
            "第1步，把每个位置近似看成平衡状态。",
            "第2步，写出绳张力在竖直方向和水平方向的分量。",
            "第3步，从平衡条件判断角度增大时两力的变化。" + solution_zh,
        ),
    )


def _hp_m3_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    m = rng.choice([2, 3, 5])
    f1 = rng.choice([12, 18, 24])
    f2 = rng.choice([2, 3, 4])
    if unseen:
        initial_speed = f1
        duration = f2 / 2
        slow = rng.choice([2, 3, 4])
        final_speed = initial_speed - slow * duration
        solution_zh = rf"速度为负而逐渐接近零，速度变化量为 $-{final_speed:g}-(-{initial_speed})={slow * duration:g}$ m/s，除以 {duration:g} s 得加速度为 +{slow} m/s²。合力与加速度同向，故为 +{m * slow} N。"
        return kc_spec(
            stem_zh=rf"一辆质量 {m} kg 的小车在水平直轨上一直向左运动，速率在 {duration:g} s 内由 {initial_speed} m/s 均匀减至 {final_speed:g} m/s。取向右为正，车上所有力的合力为多少？",
            correct_zh=rf"+{m * slow} N",
            distractors_zh=[rf"−{m * slow} N", r"0 N", rf"−{m * 10} N"],
            explanation_zh=solution_zh,
            stem_en=rf"A {m} kg cart moves left on a level track. Its speed decreases uniformly from {initial_speed} m/s to {final_speed:g} m/s in {duration:g} s without reversing. With right positive, what is the net force?",
            correct_en=rf"+{m * slow} N",
            distractors_en=[rf"−{m * slow} N", r"0 N", rf"−{m * 10} N"],
            explanation_en=rf"Velocity changes from −{initial_speed} m/s to −{final_speed:g} m/s in {duration:g} s. The acceleration is +{slow} m/s² and the net force is +{m * slow} N.",
            misc_codes=(
                "hp_accel_dir_vel_dir_mix",
                "hp_inertia_vel_depend_err",
                "hp_fbd_missing_force",
            ),
            steps_zh=(
                "第1步，将两个时刻的速率写成带符号的速度。",
                "第2步，求速度变化量并除以时间间隔。",
                "第3步，检查合力和加速度方向是否一致。" + solution_zh,
            ),
        )
    a_val = Fraction(f1 - f2, m)
    solution_zh = f"合力 $F_{{\\text{{合}}}} = {f1} - {f2} = {f1 - f2}\\text{{ N}}$ 向右，由 $a = \\frac{{F_{{\\text{{合}}}}}}{{m}} = {fmt_frac(a_val)}\\text{{ m/s}}^2$。"
    return kc_spec(
        stem_zh=f"质量为 $m = {m}\\text{{ kg}}$ 的物体在水平面上运动，竖直方向受力平衡，水平方向只受向右拉力 $F = {f1}\\text{{ N}}$ 与向左阻力 $f = {f2}\\text{{ N}}$ 共同作用，物体的瞬时加速度为：",
        stem_en=f"A ${m}\\text{{ kg}}$ block with balanced vertical forces feels only two horizontal forces, ${f1}\\text{{ N}}$ right and ${f2}\\text{{ N}}$ left. Instantaneous acceleration:",
        correct_zh=f"${fmt_frac(a_val)}\\text{{ m/s}}^2$，方向向右",
        correct_en=f"${fmt_frac(a_val)}\\text{{ m/s}}^2$ to the right",
        distractors_zh=[
            f"${fmt_frac(Fraction(f1 + f2, m))}\\text{{ m/s}}^2$，方向向右",
            f"${fmt_frac(Fraction(f1, m))}\\text{{ m/s}}^2$，方向向右",
            f"${fmt_frac(a_val)}\\text{{ m/s}}^2$，方向向左",
        ],
        distractors_en=[
            f"${fmt_frac(Fraction(f1 + f2, m))}\\text{{ m/s}}^2$ to the right",
            f"${fmt_frac(Fraction(f1, m))}\\text{{ m/s}}^2$ to the right",
            f"${fmt_frac(a_val)}\\text{{ m/s}}^2$ to the left",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"Net force is ${f1} - {f2} = {f1 - f2}\\text{{ N}}$ right, so $a = F_{{\\text{{net}}}}/m = {fmt_frac(a_val)}\\text{{ m/s}}^2$.",
        misc_codes=("hp_vector_sign_unassigned", "hp_fbd_missing_force", "sign_inversion"),
        steps_zh=(
            "第1步，取向右为正，标出水平方向的两个力。",
            "第2步，求水平方向的合力，检查竖直方向的力是否抵消。",
            "第3步，从合力和质量求加速度，核对方向。" + solution_zh,
        ),
    )


def _hp_m3_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        solution_zh = r"先把能量写成力乘距离，再除以时间。由 $1\,\mathrm{W}=1\,\mathrm{J/s}$ 得到时间指数 −3。"
        return kc_spec(
            stem_zh=r"设备铭牌上的额定功率用 W 表示。把 1 W 完全改写为国际单位制基本单位，哪一项正确？",
            correct_zh=r"$1\,\mathrm{kg}\,\mathrm{m}^2\,\mathrm{s}^{-3}$",
            distractors_zh=[
                r"$1\,\mathrm{kg}\,\mathrm{m}^2\,\mathrm{s}^{-2}$",
                r"$1\,\mathrm{kg}\,\mathrm{m}\,\mathrm{s}^{-2}$",
                r"$1\,\mathrm{kg}\,\mathrm{m}\,\mathrm{s}^{-1}$",
            ],
            explanation_zh=solution_zh,
            stem_en=r"A machine rating is specified in watts. Which expression uses SI base units to represent one watt?",
            correct_en=r"$1\,\mathrm{kg}\,\mathrm{m}^2\,\mathrm{s}^{-3}$",
            distractors_en=[
                r"$1\,\mathrm{kg}\,\mathrm{m}^2\,\mathrm{s}^{-2}$",
                r"$1\,\mathrm{kg}\,\mathrm{m}\,\mathrm{s}^{-2}$",
                r"$1\,\mathrm{kg}\,\mathrm{m}\,\mathrm{s}^{-1}$",
            ],
            explanation_en=r"Power is energy per time, with energy in force times length. Dividing one joule by one second gives the time exponent −3.",
            misc_codes=(
                "hp_derived_unit_decomp_err",
                "hp_si_base_unit_mix",
                "hp_dim_homogeneity_exp_err",
            ),
            steps_zh=(
                "第1步，先确定铭牌上给出的是能量还是功率。",
                "第2步，将能量用基本单位表示。",
                "第3步，核对单位时间内做功对应的时间指数。" + solution_zh,
            ),
        )
    solution_zh = "由 $F=ma$ 得 $\\text{N}=\\text{kg}\\cdot\\text{m}/\\text{s}^2$；由恒力沿位移方向做功的关系 $W=Fs$ 得 $\\text{J}=\\text{kg}\\cdot\\text{m}^2/\\text{s}^2$。"
    return kc_spec(
        stem_zh="在国际单位制（SI）中，牛顿（N）和焦耳（J），用质量单位 $\\text{kg}$、长度单位 $\\text{m}$、时间单位 $\\text{s}$ 表示正确的是：",
        stem_en="Express the newton (N) and the joule (J) in SI base units ($\\text{kg}, \\text{m}, \\text{s}$):",
        correct_zh="$1\\text{ N} = 1\\text{ kg}\\cdot\\text{m}/\\text{s}^2$，$1\\text{ J} = 1\\text{ kg}\\cdot\\text{m}^2/\\text{s}^2$",
        correct_en="$1\\text{ N} = 1\\text{ kg}\\cdot\\text{m}/\\text{s}^2$, $1\\text{ J} = 1\\text{ kg}\\cdot\\text{m}^2/\\text{s}^2$",
        distractors_zh=[
            "$1\\text{ N} = 1\\text{ kg}\\cdot\\text{m}/\\text{s}$，$1\\text{ J} = 1\\text{ kg}\\cdot\\text{m}/\\text{s}^2$",
            "$1\\text{ N} = 1\\text{ kg}\\cdot\\text{m}^2/\\text{s}^2$，$1\\text{ J} = 1\\text{ kg}\\cdot\\text{m}/\\text{s}^2$",
            "$1\\text{ N}$ 与 $1\\text{ J}$ 均属于力学基本单位而非导出单位",
        ],
        distractors_en=[
            "$1\\text{ N} = 1\\text{ kg}\\cdot\\text{m}/\\text{s}$, $1\\text{ J} = 1\\text{ kg}\\cdot\\text{m}/\\text{s}^2$",
            "$1\\text{ N} = 1\\text{ kg}\\cdot\\text{m}^2/\\text{s}^2$, $1\\text{ J} = 1\\text{ kg}\\cdot\\text{m}/\\text{s}^2$",
            "Both Newton and Joule are SI base units",
        ],
        explanation_zh=solution_zh,
        explanation_en="From $F=ma$ and $W=Fs$ for a constant force along the displacement, $\\text{N}=\\text{kg}\\cdot\\text{m}/\\text{s}^2$ and $\\text{J}=\\text{kg}\\cdot\\text{m}^2/\\text{s}^2$.",
        misc_codes=(
            "hp_derived_unit_decomp_err",
            "hp_dim_homogeneity_exp_err",
            "hp_si_base_unit_mix",
        ),
        steps_zh=(
            "第1步，写出质量、长度、时间的基本单位。",
            "第2步，从力和加速度的关系求牛顿的单位组成。",
            "第3步，以恒力沿位移方向做功为例，核对焦耳与牛顿相差哪个单位因子。" + solution_zh,
        ),
    )


def _hp_m3_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    m = rng.choice([50, 60])
    a = rng.choice([2, 4])
    n_val = m * (10 - a)
    if unseen:
        solution_zh = (
            rf"减速下降时加速度向上。支持力比重力大 {m * a} N，故读数为 {m * (10 + a)} N。"
        )
        return kc_spec(
            stem_zh=rf"电梯仍向下运动，速度大小每秒均匀减少 {a} m/s。质量 {m} kg 的人只受重力和测力台的支持力，随梯一起运动，取 $g=10\,\mathrm{{m/s^2}}$。脚下测力台的示数是多少？",
            correct_zh=rf"{m * (10 + a)} N",
            distractors_zh=[rf"{n_val} N", rf"{m * 10} N", r"0 N"],
            explanation_zh=solution_zh,
            stem_en=rf"A lift is still descending as its speed falls by {a} m/s each second. A {m} kg rider moves with it under only gravity and the force from the platform. What does the force plate read for $g=10\,\mathrm{{m/s^2}}$?",
            correct_en=rf"{m * (10 + a)} N",
            distractors_en=[rf"{n_val} N", rf"{m * 10} N", r"0 N"],
            explanation_en=rf"The downward speed is decreasing, so acceleration points up. The normal force exceeds the weight by {m * a} N and reads {m * (10 + a)} N.",
            misc_codes=(
                "hp_vector_sign_unassigned",
                "hp_accel_dir_vel_dir_mix",
                "hp_over_under_weight_v_a",
            ),
            steps_zh=(
                "第1步，取向上为正，比较前后两个时刻的速度代数值。",
                "第2步，根据速度变化的方向写出加速度。",
                "第3步，求出竖直支持力，再核对测力台的读数。" + solution_zh,
            ),
        )
    solution_zh = f"加速度向下，由牛顿第二定律 $mg - F_N = ma \\implies F_N = {m}(10-{a}) = {n_val}\\text{{ N}} < mg$，处于失重状态。"
    return kc_spec(
        stem_zh=f"质量为 ${m}\\text{{ kg}}$ 的人站在电梯内以牛顿为单位的台秤上，人与电梯相对静止且不扶栏杆，当电梯以 $a = {a}\\text{{ m/s}}^2$ 加速下降时（$g=10\\text{{ m/s}}^2$），台秤示数及人所处状态为：",
        stem_en=f"A ${m}\\text{{ kg}}$ person stands unsupported except by a force scale in an elevator. The rider and elevator accelerate downward together at $a={a}\\text{{ m/s}}^2$ ($g=10\\text{{ m/s}}^2$). Scale reading and state:",
        correct_zh=f"${n_val}\\text{{ N}}$，失重状态",
        correct_en=f"${n_val}\\text{{ N}}$, reduced apparent weight",
        distractors_zh=[
            f"${m * (10 + a)}\\text{{ N}}$，超重状态",
            f"${m * 10}\\text{{ N}}$，平衡状态",
            "$0\\text{ N}$，完全失重",
        ],
        distractors_en=[
            f"${m * (10 + a)}\\text{{ N}}$, increased apparent weight",
            f"${m * 10}\\text{{ N}}$, equilibrium",
            "$0\\text{ N}$, free fall",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"Downward acceleration gives $mg - N = ma \\implies N = {n_val}\\text{{ N}} < mg$ (reduced apparent weight).",
        misc_codes=("hp_over_under_weight_v_a", "hp_accel_dir_vel_dir_mix", "hp_fbd_missing_force"),
        steps_zh=(
            "第1步，只研究人，画出竖直方向的力。",
            "第2步，从加速度方向判断合力方向。",
            "第3步，求秤对人的支持力，将它与重力比较。" + solution_zh,
        ),
    )


def _hp_m3_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    m1 = rng.choice([2, 3])
    m2 = rng.choice([4, 6])
    f_tot = (m1 + m2) * rng.choice([2, 3])
    f_internal = m2 * f_tot // (m1 + m2)
    if unseen:
        solution_zh = rf"轻车只靠张力获得 {f_tot // (m1 + m2)} m/s² 的加速度。对整体，张力是内力，外拉力等于总质量乘此加速度。"
        return kc_spec(
            stem_zh=rf"两辆质量为 {m1} kg 和 {m2} kg 的小车在光滑水平直轨上用沿轨道绷紧且不可伸长的轻绳相连。使较重的车在前，沿轨道向前拉它，绳张力为 {m1 * f_tot // (m1 + m2)} N。外拉力大小是多少？",
            correct_zh=rf"{f_tot} N",
            distractors_zh=[
                rf"{m1 * f_tot // (m1 + m2)} N",
                rf"{f_internal} N",
                rf"{f_tot + f_internal} N",
            ],
            explanation_zh=solution_zh,
            stem_en=rf"Carts of {m1} kg and {m2} kg are linked by a taut inextensible massless cord on a level frictionless rail. The heavier cart leads and is pulled forward along the rail. If tension is {m1 * f_tot // (m1 + m2)} N, find the pull.",
            correct_en=rf"{f_tot} N",
            distractors_en=[
                rf"{m1 * f_tot // (m1 + m2)} N",
                rf"{f_internal} N",
                rf"{f_tot + f_internal} N",
            ],
            explanation_en=rf"The lighter cart accelerates at {f_tot // (m1 + m2)} m/s² under the tension alone. Tension is internal to the pair, so the pull equals total mass times this acceleration.",
            misc_codes=("hp_fbd_missing_force", "hp_newton_action_pair", "formula_misapplied"),
            steps_zh=(
                "第1步，画出绳两端的力和外拉力。",
                "第2步，单独分析较轻小车的水平受力，求其加速度。",
                "第3步，把两辆车作为整体求外拉力，检查绳的内力是否重复计算。" + solution_zh,
            ),
        )
    solution_zh = f"整体法求加速度 $a = \\frac{{{f_tot}}}{{{m1}+{m2}}} = {f_tot // (m1 + m2)}\\text{{ m/s}}^2$，隔离 $m_2$ 得弹力 $N = m_2 a = {f_internal}\\text{{ N}}$。"
    return kc_spec(
        stem_zh=f"光滑水平面上质量分别为 $m_1={m1}\\text{{ kg}}$ 与 $m_2={m2}\\text{{ kg}}$ 的两木块从左到右依次紧挨着放置，用水平推力 $F={f_tot}\\text{{ N}}$ 向右推 $m_1$，则 $m_1$ 与 $m_2$ 间的弹力大小为：",
        stem_en=f"Blocks $m_1={m1}\\text{{ kg}}$ and $m_2={m2}\\text{{ kg}}$ touch on a frictionless table. Pushing $m_1$ toward $m_2$ horizontally with ${f_tot}\\text{{ N}}$ gives what contact force?",
        correct_zh=f"${f_internal}\\text{{ N}}$",
        correct_en=f"${f_internal}\\text{{ N}}$",
        distractors_zh=[
            f"${f_tot - f_internal}\\text{{ N}}$",
            f"${f_tot}\\text{{ N}}$",
            f"${2 * f_tot}\\text{{ N}}$",
        ],
        distractors_en=[
            f"${f_tot - f_internal}\\text{{ N}}$",
            f"${f_tot}\\text{{ N}}$",
            f"${2 * f_tot}\\text{{ N}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"System acceleration $a = {f_tot}/({m1}+{m2})$; isolating $m_2$ gives $N = m_2 a = {f_internal}\\text{{ N}}$.",
        misc_codes=("hp_newton_action_pair", "hp_fbd_missing_force", "formula_misapplied"),
        steps_zh=(
            "第1步，把紧靠的两个木块视为整体，辨认外力。",
            "第2步，利用共同加速度单独分析右边的木块。",
            "第3步，再隔离左边木块，核对接触力大小。" + solution_zh,
        ),
    )


def _hp_m3_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        solution_zh = r"两球在重力作用下可以同步自由下落，连接绳无须承载。轻绳张力可以突变；若两球用已拉长的弹簧连接，就须另查形变量。"
        return kc_spec(
            stem_zh=r"A 在 B 正上方，两球用绷紧且不可伸长的轻绳相连。另用一根线把 A 悬在天花板下，系统静止。剪断上方悬线后，忽略空气阻力，连接绳的张力和 B 的加速度大小是多少？",
            correct_zh=r"张力为零，加速度为 $g$",
            distractors_zh=[
                r"张力为零，加速度为零",
                r"张力等于 B 的重力，加速度为零",
                r"张力等于 B 的重力，加速度为 $g$",
            ],
            explanation_zh=solution_zh,
            stem_en=r"A hangs above B. A taut inextensible massless cord links the balls and a separate thread supports A from the ceiling. Starting at rest, the top thread is cut. With no drag, what are the linking tension and B's acceleration magnitude?",
            correct_en=r"Zero tension and acceleration $g$",
            distractors_en=[
                r"Zero tension and zero acceleration",
                r"Tension equal to B's weight and zero acceleration",
                r"Tension equal to B's weight and acceleration $g$",
            ],
            explanation_en=r"Both balls can fall freely together. The cord need carry no load and its tension can jump, unlike the force in a stretched spring of fixed instantaneous length.",
            misc_codes=(
                "hp_inertia_vel_depend_err",
                "hp_spring_vs_rope_cut",
                "hp_fbd_missing_force",
            ),
            steps_zh=(
                "第1步，找出剪断后仍连接两球的物件。",
                "第2步，设想两球同时下落，判断间距能否满足绳长限制。",
                "第3步，从整体的加速度和单个球的受力核对张力。" + solution_zh,
            ),
        )
    solution_zh = "剪断瞬间弹簧弹力 $F_{\\text{弹}}=mg$ 来不及突变，$B$ 受力仍平衡故 $a_B=0$；$A$ 受重力与向下弹簧拉力共 $2mg$，故 $a_A=2g$。"
    return kc_spec(
        stem_zh="质量均为 $m$ 的小球 $A$、$B$ 用竖直轻弹簧相连，由轻绳将 $A$ 悬挂在天花板上处于静止。剪断天花板轻绳的瞬间，$A$、$B$ 的加速度的大小分别是：",
        stem_en="Equal masses $A$ and $B$ are at rest, linked by a light vertical spring and hung from a ceiling cord via $A$. Immediately after cutting the cord, the magnitudes of the accelerations of $A$ and $B$ are:",
        correct_zh="$a_A = 2g,\\; a_B = 0$",
        correct_en="$a_A = 2g,\\; a_B = 0$",
        distractors_zh=["$a_A = g,\\; a_B = g$", "$a_A = 0,\\; a_B = 2g$", "$a_A = g,\\; a_B = 0$"],
        distractors_en=["$a_A = g,\\; a_B = g$", "$a_A = 0,\\; a_B = 2g$", "$a_A = g,\\; a_B = 0$"],
        explanation_zh=solution_zh,
        explanation_en="Spring tension $mg$ cannot change instantaneously: $B$ is momentarily in force balance ($a_B=0$) while $A$ feels $2mg$ downward ($a_A=2g$).",
        misc_codes=("hp_spring_vs_rope_cut", "hp_fbd_missing_force", "hp_newton_action_pair"),
        steps_zh=(
            "第1步，用下方小球原来的静止状态确定弹簧拉力。",
            "第2步，比较悬线被剪断和弹簧长度变化所需的时间。",
            "第3步，分别对两球列瞬时受力方程，再检查整体的加速度。" + solution_zh,
        ),
    )


def _hp_m4_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        solution_zh = r"加速需要向东的切向分力，路径向北弯需要向北的法向分力。两者都不为零，合力指向东北象限。"
        return kc_spec(
            stem_zh=r"俯视质量不变的小车在水平面上的轨迹。某刻小车向东行驶，路径正在向北弯，曲率非零，且速率的瞬时变化率为正。合力的方向在哪个范围？",
            correct_zh=r"东与北之间，不含两端",
            distractors_zh=[r"正北", r"正东", r"西与北之间，不含两端"],
            explanation_zh=solution_zh,
            stem_en=r"Viewed from above, a cart of constant mass is heading east on a level surface. Its path curves north with nonzero curvature and its speed has a strictly positive time derivative. Where does the net force point?",
            correct_en=r"Between east and north, excluding both endpoints",
            distractors_en=[
                r"Due north",
                r"Due east",
                r"Between west and north, excluding both endpoints",
            ],
            explanation_en=r"Increasing speed needs an eastward tangential component. Northward curvature needs a northward normal component. Both components are nonzero.",
            misc_codes=(
                "hp_centripetal_extra_force",
                "hp_accel_dir_vel_dir_mix",
                "hp_vector_sign_unassigned",
            ),
            steps_zh=(
                "第1步，以向东和向北为两个正方向。",
                "第2步，分别根据速率变化和轨迹弯曲判断两轴上的加速度分量。",
                "第3步，合成后检查方向是否包含边界。" + solution_zh,
            ),
        )
    solution_zh = (
        "此刻速度沿轨迹切线。速率和曲率非零，合力必有指向曲线凹侧的法向分量，也可以有切向分量。"
    )
    return kc_spec(
        stem_zh="惯性系中，质量不变的物体做平面曲线运动，某时刻速率与轨迹曲率均非零，关于其速度方向、合外力方向与轨迹弯曲方向的关系，正确的是：",
        stem_en="For planar motion of a constant mass in an inertial frame at a point of nonzero speed and curvature, how do velocity, net force, and trajectory curvature relate?",
        correct_zh="瞬时速度沿轨迹切线方向，合外力指向轨迹凹侧",
        correct_en="Velocity is tangent to the path; net force points toward the concave side",
        distractors_zh=[
            "瞬时速度方向与合外力方向在同一条直线上",
            "合外力指向轨迹的凸侧，背离弯曲方向",
            "此时瞬时加速度为零",
        ],
        distractors_en=[
            "Velocity and net force remain collinear along the curve",
            "Net force points toward the convex outer side",
            "Instantaneous acceleration is zero",
        ],
        explanation_zh=solution_zh,
        explanation_en="Velocity is tangent to the path. Nonzero speed and curvature require an inward normal force component, with or without a tangential component.",
        misc_codes=(
            "hp_accel_dir_vel_dir_mix",
            "hp_vector_sign_unassigned",
            "hp_fbd_missing_force",
        ),
        steps_zh=(
            "第1步，画出轨迹在该点的切线与法线。",
            "第2步，根据速率和曲率判断法向加速度是否为零。",
            "第3步，考虑切向分量能否改变速率，再判断合力的方向范围。" + solution_zh,
        ),
    )


def _hp_m4_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    h = rng.choice([20, 45, 80])
    v0 = rng.choice([10, 15, 25])
    t = int(math.isqrt(2 * h // 10))
    x = v0 * t
    if unseen:
        solution_zh = rf"竖直初速度为零，从竖直分速度可求飞行时间为 {t} s。水平匀速，射程除以时间得 {v0} m/s。"
        return kc_spec(
            stem_zh=rf"一枚小球水平抛出，着地时水平射程为 {x} m，竖直分速度大小为 {t * 10} m/s。忽略阻力，取 $g=10\,\mathrm{{m/s^2}}$。水平初速度是多少？",
            correct_zh=rf"{v0} m/s",
            distractors_zh=[
                rf"{v0 * 2} m/s",
                rf"{v0 / 2:g} m/s",
                rf"$\sqrt{{{v0 * v0 + 100 * t * t}}}\,\mathrm{{m/s}}$",
            ],
            explanation_zh=solution_zh,
            stem_en=rf"A horizontally launched ball travels {x} m horizontally and lands with vertical speed {t * 10} m/s. With no drag and $g=10\,\mathrm{{m/s^2}}$, find the launch speed.",
            correct_en=rf"{v0} m/s",
            distractors_en=[
                rf"{v0 * 2} m/s",
                rf"{v0 / 2:g} m/s",
                rf"$\sqrt{{{v0 * v0 + 100 * t * t}}}\,\mathrm{{m/s}}$",
            ],
            explanation_en=rf"Vertical motion starts from rest, so the flight lasts {t} s. Dividing the range by this time gives {v0} m/s.",
            misc_codes=("hp_projectile_vx_vy_mix", "hp_kinematics_avg_v_err", "formula_misapplied"),
            steps_zh=(
                "第1步，从竖直方向的初末速度求飞行时间。",
                "第2步，确定水平位移与该段时间的关系。",
                "第3步，比较落地合速度和水平分速度，核对所求的量。" + solution_zh,
            ),
        )
    solution_zh = f"竖直自由落体 $t = \\sqrt{{\\frac{{2h}}{{g}}}} = \\sqrt{{\\frac{{{2 * h}}}{{10}}}} = {t}\\text{{ s}}$，水平射程 $x = v_0 t = {v0}\\times {t} = {x}\\text{{ m}}$。"
    return kc_spec(
        stem_zh=f"从高 $h = {h}\\text{{ m}}$ 处以初速度 $v_0 = {v0}\\text{{ m/s}}$ 水平抛出小球（$g=10\\text{{ m/s}}^2$，不计空气阻力），小球落地时的水平射程为：",
        stem_en=f"A ball is launched horizontally at $v_0={v0}\\text{{ m/s}}$ from height $h={h}\\text{{ m}}$ ($g=10\\text{{ m/s}}^2$, no air resistance). Horizontal range:",
        correct_zh=f"${x}\\text{{ m}}$",
        correct_en=f"${x}\\text{{ m}}$",
        distractors_zh=[
            f"$\\frac{{{x}}}{{\\sqrt{{2}}}}\\text{{ m}}$",
            f"${x * 2}\\text{{ m}}$",
            f"$\\sqrt{{{x * x + h * h}}}\\text{{ m}}$",
        ],
        distractors_en=[
            f"$\\frac{{{x}}}{{\\sqrt{{2}}}}\\text{{ m}}$",
            f"${x * 2}\\text{{ m}}$",
            f"$\\sqrt{{{x * x + h * h}}}\\text{{ m}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"Flight time $t = \\sqrt{{2h/g}} = {t}\\text{{ s}}$, so horizontal range $x = v_0 t = {x}\\text{{ m}}$.",
        misc_codes=("formula_misapplied", "hp_projectile_vx_vy_mix", "hp_disp_vs_dist_scalar_err"),
        steps_zh=(
            "第1步，分解初速度，写出两方向各自的加速度。",
            "第2步，用竖直位移确定抛出到落地的时间。",
            "第3步，核对水平方向的速度是否变化，再求水平射程。" + solution_zh,
        ),
    )


def _hp_m4_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    index = rng.choice(range(12))
    if unseen:
        reference_speed = index + 2
        radius = reference_speed**2 / 10
        factor = rng.choice([0.5, 1.0, 1.5, 2.0])
        speed = reference_speed * factor
        mass = rng.choice([2, 4, 6])
        weight = mass * 10
        inward = weight * factor**2
        rod = inward - weight

        def describe(force: float) -> tuple[str, str]:
            if not force:
                return "零", "Zero"
            direction, en = ("向下", "downward") if force > 0 else ("向上", "upward")
            return f"{direction} {abs(force):g} N", f"{abs(force):g} N {en}"

        # Contrast the rod force with a reversed force, the resultant and a zero-force assumption.
        opposite = -rod if rod else -weight
        limit = 0 if rod else 2 * weight
        wrong = [describe(value) for value in (opposite, inward, limit)]
        result_zh, result_en = describe(rod)
        solution_zh = rf"最高点向下为正。所需合力 $mv^2/r={inward:g}$ N，重力为 {weight} N。杆力的代数值为 ${inward:g}-{weight}={rod:g}$ N，所以杆力为{result_zh}。"
        return kc_spec(
            stem_zh=rf"长 {radius} m 的轻杆一端固定在光滑转轴上，另一端连接 {mass} kg 小球。小球只受重力与杆的作用，以 {speed:g} m/s 的速率通过竖直圆的最高点。取 $g=10\,\mathrm{{m/s^2}}$。此时杆对球的力是多少？",
            correct_zh=result_zh,
            distractors_zh=[z for z, _ in wrong],
            explanation_zh=solution_zh,
            stem_en=rf"A {mass} kg bead on a rigid light rod of length {radius} m passes the top of a vertical circle at {speed:g} m/s. Only the rod and gravity act on it. With a fixed smooth pivot and $g=10\,\mathrm{{m/s^2}}$, find the force of the rod on the bead.",
            correct_en=result_en,
            distractors_en=[e for _, e in wrong],
            explanation_en=rf"Taking downward as positive, the net force is $mv^2/r={inward:g}$ N and the weight is {weight} N. The signed rod force is ${inward:g}-{weight}={rod:g}$ N. The rod force is {result_en}.",
            misc_codes=(
                "hp_vector_sign_unassigned",
                "hp_centripetal_extra_force",
                "hp_vert_circ_rope_vs_rod",
            ),
            steps_zh=(
                "第1步，取指向圆心为正，画出重力并为杆力假设正方向。",
                "第2步，根据半径和速率求所需径向合力。",
                "第3步，列带符号的径向方程并解释杆力符号。" + solution_zh,
            ),
        )
    r_m = (0.4, 0.5, 0.9, 1.0, 1.6, 2.0, 2.5, 3.6, 4.0, 4.9, 6.4, 9.0)[index]
    v_ok = math.sqrt(10.0 * r_m)
    solution_zh = f"轻绳在最高点仅能提供拉力，临界时拉力为零、重力充当向心力：$mg = m\\frac{{v^2}}{{L}} \\implies v = \\sqrt{{gL}} \\approx {v_ok:.1f}\\text{{ m/s}}$。轻杆可以提供推力，不能套用该条件。"
    return kc_spec(
        stem_zh=f"用长为 $L = {r_m}\\text{{ m}}$ 的不可伸长的轻绳拴住小球在竖直平面内绕固定点做圆周运动，只计重力和绳的拉力（$g=10\\text{{ m/s}}^2$），小球恰能通过最高点时的速度大小约为（取到 0.1 m/s）：",
        stem_en=f"A ball on a light string of length $L={r_m}\\text{{ m}}$ moves in a vertical circle about a fixed pivot under gravity and tension alone ($g=10\\text{{ m/s}}^2$). Minimum top speed to the nearest 0.1 m/s:",
        correct_zh=f"${v_ok:.1f}\\text{{ m/s}}$",
        correct_en=f"${v_ok:.1f}\\text{{ m/s}}$",
        distractors_zh=[
            "$0.0\\text{ m/s}$",
            f"${math.sqrt(30 * r_m):.1f}\\text{{ m/s}}$",
            f"${math.sqrt(20 * r_m):.1f}\\text{{ m/s}}$",
        ],
        distractors_en=[
            "$0.0\\text{ m/s}$",
            f"${math.sqrt(30 * r_m):.1f}\\text{{ m/s}}$",
            f"${math.sqrt(20 * r_m):.1f}\\text{{ m/s}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"At critical speed, rope tension is zero so $mg = mv^2/L \\implies v = \\sqrt{{gL}} \\approx {v_ok:.1f}\\text{{ m/s}}$.",
        misc_codes=("hp_vert_circ_rope_vs_rod", "hp_kinetic_thm_frame_err", "formula_misapplied"),
        steps_zh=(
            "第1步，画出轻绳系球在最高点的受力图。",
            "第2步，用径向方程表示绳的拉力，并写出拉力的取值限制。",
            "第3步，从临界条件求允许的最小速率，最后再取近似值。" + solution_zh,
        ),
    )


def _hp_m4_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    t1 = rng.choice([2, 3])
    scale = rng.choice([2, 3, 4])
    axis_ratio = scale**2
    period_ratio = scale**3
    t2 = period_ratio * t1
    if unseen:
        solution_zh = f"以轨道半长轴应用开普勒第三定律。两周期之比为 {period_ratio}，所求长度比的立方等于 {period_ratio**2}，故长度比为 {axis_ratio}。"
        return kc_spec(
            stem_zh=rf"两艘质量可忽略的探测器都只受同一颗行星的引力，甲为圆轨道，周期 {t1} h；乙为椭圆轨道，周期 {t2} h。乙的轨道半长轴与甲的轨道半径之比是多少？",
            correct_zh=str(axis_ratio),
            distractors_zh=[str(period_ratio), str(scale), str(period_ratio**2)],
            explanation_zh=solution_zh,
            stem_en=rf"Two test probes orbit the same planet. One has a circular orbit of period {t1} h. The other has an elliptical orbit of period {t2} h. Find the semimajor axis of the ellipse divided by the circular radius.",
            correct_en=str(axis_ratio),
            distractors_en=[str(period_ratio), str(scale), str(period_ratio**2)],
            explanation_en=f"Use the semimajor axis in Kepler's third law. The period ratio is {period_ratio}, so the cube of the length ratio is {period_ratio**2}. The length ratio is {axis_ratio}.",
            misc_codes=("hp_orbit_r_v_energy_err", "domain_boundary_omitted", "formula_misapplied"),
            steps_zh=(
                "第1步，比较两个轨道的中心天体并确认题给的周期单位。",
                "第2步，确定椭圆中应选用的轨道长度参数。",
                "第3步，从周期之比反求长度比，再代回核对。" + solution_zh,
            ),
        )
    solution_zh = f"由开普勒第三定律 $\\frac{{r^3}}{{T^2}} = k$ 得 $\\frac{{T_2}}{{T_1}} = \\left(\\frac{{r_2}}{{r_1}}\\right)^{{3/2}} = {axis_ratio}^{{3/2}} = {period_ratio}$，故 $T_2 = {t2}\\text{{ 年}}$。"
    return kc_spec(
        stem_zh=f"质量可忽略的两颗行星绕同一恒星做匀速圆周运动，轨道半径之比 $r_1 : r_2 = 1 : {axis_ratio}$。已知内侧行星周期 $T_1 = {t1}\\text{{ 年}}$，则外侧行星周期 $T_2$ 为：",
        stem_en=f"Two planets of negligible mass orbit the same star in circles with radii $r_1:r_2 = 1:{axis_ratio}$. If $T_1 = {t1}\\text{{ yr}}$, find $T_2$:",
        correct_zh=f"${t2}\\text{{ 年}}$",
        correct_en=f"${t2}\\text{{ yr}}$",
        distractors_zh=[
            f"${axis_ratio * t1}\\text{{ 年}}$",
            f"${axis_ratio**2 * t1}\\text{{ 年}}$",
            f"${scale * t1}\\text{{ 年}}$",
        ],
        distractors_en=[
            f"${axis_ratio * t1}\\text{{ yr}}$",
            f"${axis_ratio**2 * t1}\\text{{ yr}}$",
            f"${scale * t1}\\text{{ yr}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"Kepler's third law gives $T_2/T_1 = (r_2/r_1)^{{3/2}} = {axis_ratio}^{{3/2}} = {period_ratio}$, so $T_2 = {t2}\\text{{ yr}}$.",
        misc_codes=("hp_orbit_r_v_energy_err", "formula_misapplied", "domain_boundary_omitted"),
        steps_zh=(
            "第1步，核对两颗行星能否共用同一比例常量。",
            "第2步，列周期比的平方和轨道半径比的关系。",
            "第3步，取正根并按内外轨道核对周期的长短。" + solution_zh,
        ),
    )


def _hp_m4_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        solution_zh = r"切向推进改变速率；同一位置的引力加速度仍为 $GM/r^2$。新轨道非圆，不能用圆轨速率替代此时速率。"
        return kc_spec(
            stem_zh=r"卫星绕行星做圆周运动，在某点受到沿瞬时速度方向的短暂推力，随后转入有界椭圆轨道。与点火前瞬间相比，熄火瞬间的速度大小和引力加速度大小如何变化？忽略点火期间的位置变化。",
            correct_zh=r"速率增大，引力加速度不变",
            distractors_zh=[
                r"速率减小，引力加速度不变",
                r"速率增大，引力加速度增大",
                r"速率不变，引力加速度减小",
            ],
            explanation_zh=solution_zh,
            stem_en=r"A satellite in a circular orbit receives a brief prograde boost into a bound ellipse. Compare the speed and gravitational acceleration magnitude immediately after and before the impulse, at the same position.",
            correct_en=r"Speed increases, gravitational acceleration is unchanged",
            distractors_en=[
                r"Speed falls, gravitational acceleration is unchanged",
                r"Speed and gravitational acceleration both increase",
                r"Speed stays fixed, gravitational acceleration falls",
            ],
            explanation_en=r"The tangential impulse increases speed. At fixed radius gravity is still $GM/r^2$. A circular speed formula does not apply to this point on the ellipse.",
            misc_codes=(
                "hp_orbit_r_v_energy_err",
                "hp_centripetal_extra_force",
                "hp_accel_dir_vel_dir_mix",
            ),
            steps_zh=(
                "第1步，标明点火前的瞬时速度和推力的方向。",
                "第2步，比较冲量作用前后的速率并核对轨道形状。",
                "第3步，按同一位置计算引力加速度，检查是否仍能套用圆轨道方程。" + solution_zh,
            ),
        )
    solution_zh = "万有引力提供向心力：$v = \\sqrt{\\frac{GM}{r}}$、$T = 2\\pi\\sqrt{\\frac{r^3}{GM}}$，遵循“高轨低速大周期”。"
    return kc_spec(
        stem_zh="只计球形地球的中心引力。两颗人造地球卫星 $A$、$B$ 分别在半径 $r_A < r_B$ 的圆轨道上绕地球运行，则关于它们的线速度大小 $v$ 与周期 $T$，正确的是：",
        stem_en="Under only the central gravity of Earth, satellites $A$ and $B$ orbit Earth in circular orbits with $r_A < r_B$. Compare speed $v$ and period $T$:",
        correct_zh="$v_A > v_B,\\; T_A < T_B$",
        correct_en="$v_A > v_B,\\; T_A < T_B$",
        distractors_zh=[
            "$v_A < v_B,\\; T_A < T_B$",
            "$v_A > v_B,\\; T_A > T_B$",
            "$v_A < v_B,\\; T_A > T_B$",
        ],
        distractors_en=[
            "$v_A < v_B,\\; T_A < T_B$",
            "$v_A > v_B,\\; T_A > T_B$",
            "$v_A < v_B,\\; T_A > T_B$",
        ],
        explanation_zh=solution_zh,
        explanation_en="$v = \\sqrt{GM/r}$ decreases with $r$ while $T = 2\\pi\\sqrt{r^3/GM}$ increases with $r$.",
        misc_codes=("hp_orbit_r_v_energy_err", "formula_misapplied", "hp_centripetal_extra_force"),
        steps_zh=(
            "第1步，只考虑地球引力，列圆轨道上的径向方程。",
            "第2步，从线速度大小和周长求周期。",
            "第3步，分别判断两式中半径的指数和大小关系。" + solution_zh,
        ),
    )


def _hp_m5_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    f = rng.choice([10, 20, 30])
    s = rng.choice([4, 5, 6])
    w = f * s // 2
    if unseen:
        solution_zh = (
            rf"沿位移方向的分力为 −{f // 2} N。此分力乘位移大小给出 −{w} J，垂直分力不做功。"
        )
        return kc_spec(
            stem_zh=rf"货车沿水平直路前进 {s} m，牵索给车的恒力为 {f} N，方向与位移成 $120^\circ$。仅这根索对车所做的功是多少？",
            correct_zh=rf"−{w} J",
            distractors_zh=[rf"+{w} J", rf"−{2 * w} J", r"0 J"],
            explanation_zh=solution_zh,
            stem_en=rf"A cart travels {s} m along a level line. A cable pulls with a constant {f} N at $120^\circ$ to the displacement. What work does the cable do on the cart?",
            correct_en=rf"−{w} J",
            distractors_en=[rf"+{w} J", rf"−{2 * w} J", r"0 J"],
            explanation_en=rf"The component along the motion is −{f // 2} N. Its work is −{w} J. The perpendicular component does no work.",
            misc_codes=("sign_inversion", "hp_work_angle_cos_omitted", "formula_misapplied"),
            steps_zh=(
                "第1步，以行进方向为正，画出牵索拉力。",
                "第2步，标出题给钝角，求平行于位移的分量。",
                "第3步，计算该力的功并核对正负。" + solution_zh,
            ),
        )
    solution_zh = f"恒力做功公式 $W = Fs\\cos\\theta = {f}\\times {s}\\times \\cos 60^\\circ = {w}\\text{{ J}}$。"
    return kc_spec(
        stem_zh=f"恒力 $F = {f}\\text{{ N}}$ 与水平位移方向成 $60^\\circ$ 斜向上拉物块沿水平面移动 $s = {s}\\text{{ m}}$，该力对物块做的功为：",
        stem_en=f"A constant force $F={f}\\text{{ N}}$ at $60^\\circ$ to the displacement, angled upward, pulls a block $s={s}\\text{{ m}}$ horizontally. Work done by $F$:",
        correct_zh=f"${w}\\text{{ J}}$",
        correct_en=f"${w}\\text{{ J}}$",
        distractors_zh=[
            f"${f * s}\\text{{ J}}$",
            f"${-w}\\text{{ J}}$",
            f"${w}\\sqrt{{3}}\\text{{ J}}$",
        ],
        distractors_en=[
            f"${f * s}\\text{{ J}}$",
            f"${-w}\\text{{ J}}$",
            f"${w}\\sqrt{{3}}\\text{{ J}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"$W = Fs\\cos 60^\\circ = {f}({s})(0.5) = {w}\\text{{ J}}$.",
        misc_codes=("hp_work_angle_cos_omitted", "sign_inversion", "formula_misapplied"),
        steps_zh=(
            "第1步，比较拉力和实际位移的方向。",
            "第2步，求沿位移方向的拉力分量。",
            "第3步，由恒力的功核对符号和焦耳单位。" + solution_zh,
        ),
    )


def _hp_m5_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    p_kw = rng.choice([80, 120, 160])
    f_res = rng.choice([2000, 4000])
    v_max = p_kw * 1000 // f_res
    if unseen:
        ratio = rng.choice([2, 4, 5])
        speed = v_max / ratio
        pull = ratio * f_res
        net = pull - f_res
        solution_zh = (
            rf"用此刻速率求牵引力，$F=P/v={pull}\,\mathrm{{N}}$，再减去阻力，合力为 {net} N。"
        )
        return kc_spec(
            stem_zh=rf"车辆在平路上以恒定牵引功率 {p_kw} kW 加速，阻力恒为 {f_res} N。当速率为 {speed:g} m/s 时，水平合力大小是多少？",
            correct_zh=rf"{net} N",
            distractors_zh=[rf"{pull} N", r"0 N", rf"{pull + f_res} N"],
            explanation_zh=solution_zh,
            stem_en=rf"A vehicle accelerates on a level road at constant tractive power {p_kw} kW against a constant {f_res} N drag. At {speed:g} m/s, what is the magnitude of the net horizontal force?",
            correct_en=rf"{net} N",
            distractors_en=[rf"{pull} N", r"0 N", rf"{pull + f_res} N"],
            explanation_en=rf"Divide instantaneous power by speed for a tractive force of {pull} N. Subtracting drag leaves {net} N.",
            misc_codes=(
                "hp_fbd_missing_force",
                "hp_startup_const_p_vs_a",
                "hp_vector_sign_unassigned",
            ),
            steps_zh=(
                "第1步，把给出的速率与牵引功率换成国际单位。",
                "第2步，根据瞬时功率求出这一刻的牵引力。",
                "第3步，沿着运动方向合成所有水平力，检查加速的条件。" + solution_zh,
            ),
        )
    solution_zh = f"达到最大速度时牵引力等于阻力 $F = f = {f_res}\\text{{ N}}$，由 $P = Fv_m$ 得 $v_m = \\frac{{{p_kw}\\times 1000}}{{{f_res}}} = {v_max}\\text{{ m/s}}$。"
    return kc_spec(
        stem_zh=f"忽略传动损失，汽车可持续提供的最大牵引功率 $P = {p_kw}\\text{{ kW}}$，在平直公路上行驶所受恒定阻力 $f = {f_res}\\text{{ N}}$，则汽车在该条件下能维持的最大行驶速率 $v_m$ 为：",
        stem_en=f"A car on a level road has maximum sustained tractive power $P={p_kw}\\text{{ kW}}$ against constant drag $f={f_res}\\text{{ N}}$. Maximum sustainable speed $v_m$:",
        correct_zh=f"${v_max}\\text{{ m/s}}$",
        correct_en=f"${v_max}\\text{{ m/s}}$",
        distractors_zh=[
            f"${v_max // 2}\\text{{ m/s}}$",
            f"${v_max * 2}\\text{{ m/s}}$",
            f"${v_max / 1000:g}\\text{{ m/s}}$",
        ],
        distractors_en=[
            f"${v_max // 2}\\text{{ m/s}}$",
            f"${v_max * 2}\\text{{ m/s}}$",
            f"${v_max / 1000:g}\\text{{ m/s}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"At top speed $F = f$, so $v_m = P/f = ({p_kw}\\times 10^3)/{f_res} = {v_max}\\text{{ m/s}}$.",
        misc_codes=("hp_startup_const_p_vs_a", "hp_power_avg_vs_inst_mix", "hp_si_base_unit_mix"),
        steps_zh=(
            "第1步，把牵引功率换算为瓦特。",
            "第2步，分析汽车持续以最大速率匀速行驶时的水平受力。",
            "第3步，用此时的牵引功率和牵引力反求速率。" + solution_zh,
        ),
    )


def _hp_m5_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    m = rng.choice([2, 4])
    v1 = rng.choice([2, 4])
    v2 = v1 + rng.choice([4, 6])
    dw = m * (v2 * v2 - v1 * v1) // 2
    if unseen:
        solution_zh = rf"动能增加 {dw} J，等于两个力做功之和。拉力做功既补偿阻力消耗又增加动能，共 {dw + m * v1} J。"
        return kc_spec(
            stem_zh=rf"在地面参考系中，{m} kg 物块在水平面上从 {v1} m/s 加速到 {v2} m/s，阻力做功 −{m * v1} J。除阻力外只有水平拉力做功。拉力做多少功？",
            correct_zh=rf"{dw + m * v1} J",
            distractors_zh=[rf"{dw} J", rf"{dw - m * v1} J", rf"{m * v2 * v2 // 2 + m * v1} J"],
            explanation_zh=solution_zh,
            stem_en=rf"In the ground frame a {m} kg block speeds up on a level surface from {v1} to {v2} m/s. Resistance does −{m * v1} J of work. Only the horizontal pull also does work. Find its work.",
            correct_en=rf"{dw + m * v1} J",
            distractors_en=[rf"{dw} J", rf"{dw - m * v1} J", rf"{m * v2 * v2 // 2 + m * v1} J"],
            explanation_en=rf"The kinetic energy increases by {dw} J. The pull must supply that increase plus {m * v1} J lost to resistance, or {dw + m * v1} J.",
            misc_codes=("hp_energy_conserv_noncons", "sign_inversion", "hp_kinetic_thm_frame_err"),
            steps_zh=(
                "第1步，以物块为研究对象，计算初末动能之差。",
                "第2步，写出这段位移内每个做功的力及功的符号。",
                "第3步，从总功分离出拉力的功并回代。" + solution_zh,
            ),
        )
    solution_zh = f"由动能定理 $W_{{\\text{{合}}}} = \\frac{{1}}{{2}}mv_2^2 - \\frac{{1}}{{2}}mv_1^2 = \\frac{{1}}{{2}}\\times {m}\\times({v2}^2-{v1}^2) = {dw}\\text{{ J}}$。"
    return kc_spec(
        stem_zh=f"地面参考系中，质量为 $m = {m}\\text{{ kg}}$ 的质点速率从 $v_1 = {v1}\\text{{ m/s}}$ 增大到 $v_2 = {v2}\\text{{ m/s}}$，合外力对该物体做的总功为：",
        stem_en=f"In the ground frame a ${m}\\text{{ kg}}$ particle speeds up from $v_1={v1}\\text{{ m/s}}$ to $v_2={v2}\\text{{ m/s}}$. Net work done on it:",
        correct_zh=f"${dw}\\text{{ J}}$",
        correct_en=f"${dw}\\text{{ J}}$",
        distractors_zh=[
            f"${m * (v2 - v1) ** 2 // 2}\\text{{ J}}$",
            f"${2 * dw}\\text{{ J}}$",
            f"${m * (v2 - v1)}\\text{{ J}}$",
        ],
        distractors_en=[
            f"${m * (v2 - v1) ** 2 // 2}\\text{{ J}}$",
            f"${2 * dw}\\text{{ J}}$",
            f"${m * (v2 - v1)}\\text{{ J}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"Work-energy theorem: $W_{{\\text{{net}}}} = \\frac{{1}}{{2}}m(v_2^2 - v_1^2) = {dw}\\text{{ J}}$.",
        misc_codes=("formula_misapplied", "hp_kinetic_thm_frame_err", "hp_dim_homogeneity_exp_err"),
        steps_zh=(
            "第1步，在同一惯性系中读取初末速率。",
            "第2步，分别写出两时刻的动能。",
            "第3步，计算动能的变化量，核对合力做功的正负和单位。" + solution_zh,
        ),
    )


def _hp_m5_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    f_fric = rng.choice([5, 8, 10])
    ds_rel = rng.choice([2, 3, 4])
    q_heat = f_fric * ds_rel
    if unseen:
        solution_zh = rf"取向右为正，相对滑动距离为 ${ds_rel}-(-{ds_rel * 2})={3 * ds_rel}\,\mathrm{{m}}$。乘摩擦力大小得 {3 * q_heat} J。"
        return kc_spec(
            stem_zh=rf"物块尚未和水平传送带共速。某段时间内二者无换向，物块向右走 {ds_rel} m，传送带表面向左走 {2 * ds_rel} m，滑动摩擦力大小恒为 {f_fric} N。这段时间接触面生热多少？",
            correct_zh=rf"{q_heat * 3} J",
            distractors_zh=[rf"{q_heat} J", rf"{q_heat * 2} J", rf"−{q_heat * 3} J"],
            explanation_zh=solution_zh,
            stem_en=rf"Before matching speeds, a block moves {ds_rel} m right as the belt surface moves {2 * ds_rel} m left. Neither reverses during this interval. With constant sliding friction {f_fric} N, how much heat is generated?",
            correct_en=rf"{q_heat * 3} J",
            distractors_en=[rf"{q_heat} J", rf"{q_heat * 2} J", rf"−{q_heat * 3} J"],
            explanation_en=rf"With right positive, the slip distance is ${ds_rel}-(-{ds_rel * 2})={3 * ds_rel}\,\mathrm{{m}}$. Multiplying by the friction magnitude yields {q_heat * 3} J.",
            misc_codes=(
                "hp_friction_heat_abs_vs_rel",
                "hp_conveyor_scratch_vs_disp",
                "sign_inversion",
            ),
            steps_zh=(
                "第1步，取向右为正分别写下两物体位移。",
                "第2步，根据滑动方向是否改变确定相对滑动路程。",
                "第3步，将生热与两个摩擦力做功之和比较，核对符号。" + solution_zh,
            ),
        )
    solution_zh = f"两接触面上的滑动摩擦力做功之和为负，绝对值等于摩擦生热：$Q = f \\cdot \\Delta s_{{\\text{{相对}}}} = {f_fric}\\times {ds_rel} = {q_heat}\\text{{ J}}$。"
    return kc_spec(
        stem_zh=f"物块滑上传送带后，与传送带之间滑动摩擦力大小恒为 $f = {f_fric}\\text{{ N}}$，从滑上到共速期间两者相对滑动路程 $\\Delta s_{{\\text{{相对}}}} = {ds_rel}\\text{{ m}}$，摩擦产生的内能 $Q$ 为：",
        stem_en=f"A block slides on a belt with kinetic friction $f={f_fric}\\text{{ N}}$ over relative slip distance ${ds_rel}\\text{{ m}}$. Thermal energy $Q$ generated:",
        correct_zh=f"${q_heat}\\text{{ J}}$",
        correct_en=f"${q_heat}\\text{{ J}}$",
        distractors_zh=[f"${q_heat * 2}\\text{{ J}}$", f"${-q_heat}\\text{{ J}}$", "$0\\text{ J}$"],
        distractors_en=[f"${q_heat * 2}\\text{{ J}}$", f"${-q_heat}\\text{{ J}}$", "$0\\text{ J}$"],
        explanation_zh=solution_zh,
        explanation_en=f"Frictional heat equals $Q = f \\cdot \\Delta s_{{\\text{{rel}}}} = {f_fric} \\times {ds_rel} = {q_heat}\\text{{ J}}$.",
        misc_codes=("hp_friction_heat_abs_vs_rel", "sign_inversion", "hp_energy_conserv_noncons"),
        steps_zh=(
            "第1步，将物块和带面作为一对接触面。",
            "第2步，辨认给出的路程对应哪个参照物。",
            "第3步，用相对滑动路程计算生热，核对是否把同一对接触面重复计算。" + solution_zh,
        ),
    )


def _hp_m5_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    m = rng.choice([2, 3])
    elevation = rng.choice([2, 3, 4, 5, 6, 7])
    drop = rng.choice([5, 20, 45])
    v_ok = int(math.isqrt(20 * drop))
    if unseen:
        # The doubled rise and the final altitude may coincide. In that case
        # use the error of subtracting the starting altitude from the rise.
        wrong_rise = 2 * drop if drop != elevation else drop - elevation
        solution_zh = rf"动能全部转化为重力势能，从 $mgh=mv^2/2$ 约去质量，得 $h=v^2/(2g)={drop}\,\mathrm{{m}}$。"
        return kc_spec(
            stem_zh=rf"一辆 {m} kg 小车以 {v_ok} m/s 从离地 {elevation} m 的底端沿足够长的固定光滑斜面上滑，取 $g=10\,\mathrm{{m/s^2}}$。忽略空气阻力和转动，小车第一次停下时比底端升高多少？",
            correct_zh=rf"{drop} m",
            distractors_zh=[rf"{wrong_rise} m", rf"{drop / 2:g} m", rf"{drop + elevation} m"],
            explanation_zh=solution_zh,
            stem_en=rf"A {m} kg cart enters a long, fixed, smooth ramp at a height of {elevation} m above the ground at {v_ok} m/s. Neglect air resistance and rotation and take $g=10\,\mathrm{{m/s^2}}$. Find the vertical rise before the first stop.",
            correct_en=rf"{drop} m",
            distractors_en=[rf"{wrong_rise} m", rf"{drop / 2:g} m", rf"{drop + elevation} m"],
            explanation_en=rf"Kinetic energy becomes gravitational potential energy. The mass cancels in $mgh=mv^2/2$, giving a rise of {drop} m.",
            misc_codes=(
                "formula_misapplied",
                "hp_kinetic_thm_frame_err",
                "hp_grav_pe_zero_ref_err",
            ),
            steps_zh=(
                "第1步，确定计算过程的起点和终点。",
                "第2步，将重力势能变化用两端的高度差表示。",
                "第3步，用初末速度和高度差检查机械能是否守恒。" + solution_zh,
            ),
        )
    solution_zh = f"机械能守恒：$mg\\Delta h = \\frac{{1}}{{2}}mv^2 \\implies v = \\sqrt{{2g\\Delta h}} = \\sqrt{{2\\times 10\\times {drop}}} = {v_ok}\\text{{ m/s}}$。"
    return kc_spec(
        stem_zh=f"质量为 ${m}\\text{{ kg}}$ 的小球从离地高 ${drop + elevation}\\text{{ m}}$ 处由静止下落（不计空气阻力，$g=10\\text{{ m/s}}^2$），当它下落了 ${drop}\\text{{ m}}$ 高度时的速度大小为：",
        stem_en=f"A ${m}\\text{{ kg}}$ ball is dropped from rest at a height of ${drop + elevation}\\text{{ m}}$ above the ground ($g=10\\text{{ m/s}}^2$, no drag). Speed after falling ${drop}\\text{{ m}}$:",
        correct_zh=f"${v_ok}\\text{{ m/s}}$",
        correct_en=f"${v_ok}\\text{{ m/s}}$",
        distractors_zh=[
            f"${v_ok // 2}\\text{{ m/s}}$",
            f"${v_ok * 2}\\text{{ m/s}}$",
            f"$\\sqrt{{{20 * (drop + elevation)}}}\\text{{ m/s}}$",
        ],
        distractors_en=[
            f"${v_ok // 2}\\text{{ m/s}}$",
            f"${v_ok * 2}\\text{{ m/s}}$",
            f"$\\sqrt{{{20 * (drop + elevation)}}}\\text{{ m/s}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"Energy conservation gives $v = \\sqrt{{2g\\Delta h}} = \\sqrt{{20\\times {drop}}} = {v_ok}\\text{{ m/s}}$.",
        misc_codes=("formula_misapplied", "hp_kinetic_thm_frame_err", "hp_grav_pe_zero_ref_err"),
        steps_zh=(
            "第1步，以小球和地球为系统检查机械能守恒的条件。",
            "第2步，辨别初始高度、下落距离和剩余高度。",
            "第3步，由能量变化求速率，再用自由落体规律核对。" + solution_zh,
        ),
    )


def _hp_m6_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    m = rng.choice([1, 2])
    v_in = rng.choice([5, 7])
    v_out = rng.choice([2, 3])
    dp = m * (v_in + v_out)
    if unseen:
        per_second = rng.choice([5, 10, 20])
        duration = 1 / per_second
        solution_zh = rf"末速度为负，动量变化量为 ${m}(-{v_out}-{v_in})=-{dp}\,\mathrm{{N\,s}}$。冲量除以接触时间得 −{dp * per_second} N。"
        return kc_spec(
            stem_zh=rf"在光滑水平面上，{m} kg 滑块沿正向以 {v_in} m/s 撞上缓冲器，以 {v_out} m/s 弹回。接触时间为 {duration:.2f} s，取入射方向为正，缓冲器对滑块的水平平均力是多少？",
            correct_zh=rf"−{dp * per_second} N",
            distractors_zh=[
                rf"+{dp * per_second} N",
                rf"−{m * (v_in - v_out) * per_second} N",
                rf"−{dp} N",
            ],
            explanation_zh=solution_zh,
            stem_en=rf"A {m} kg slider hits a bumper at {v_in} m/s on a smooth horizontal track and rebounds at {v_out} m/s. Contact lasts {duration:.2f} s. With the incident direction positive, find the mean horizontal force of the bumper on the slider.",
            correct_en=rf"−{dp * per_second} N",
            distractors_en=[
                rf"+{dp * per_second} N",
                rf"−{m * (v_in - v_out) * per_second} N",
                rf"−{dp} N",
            ],
            explanation_en=rf"The final velocity is negative. The momentum change is −{dp} N·s, so the average force over {duration:.2f} s is −{dp * per_second} N.",
            misc_codes=(
                "hp_vector_sign_unassigned",
                "hp_momentum_scalar_add",
                "hp_impulse_thm_net_force",
            ),
            steps_zh=(
                "第1步，按入射方向为正填写初末速度。",
                "第2步，写出缓冲器的水平冲量，核对反弹方向。",
                "第3步，由作用时间求平均力，检查结果的符号与单位。" + solution_zh,
            ),
        )
    solution_zh = f"规定反弹方向为正，初速度为 $-{v_in}\\text{{ m/s}}$，由动量定理 $I = m v_2 - m v_1 = {m}({v_out} - (-{v_in})) = {dp}\\text{{ N}}\\cdot\\text{{s}}$。"
    return kc_spec(
        stem_zh=f"质量为 $m = {m}\\text{{ kg}}$ 的小球以 ${v_in}\\text{{ m/s}}$ 水平撞向竖直墙壁，碰撞后以 ${v_out}\\text{{ m/s}}$ 反向弹回。碰撞时间极短，忽略重力冲量，墙对小球的冲量大小为：",
        stem_en=f"A ${m}\\text{{ kg}}$ ball hits a vertical wall normally at ${v_in}\\text{{ m/s}}$ and rebounds at ${v_out}\\text{{ m/s}}$ in the opposite direction. Neglect gravitational impulse. Magnitude of the impulse from the wall:",
        correct_zh=f"${dp}\\text{{ N}}\\cdot\\text{{s}}$",
        correct_en=f"${dp}\\text{{ N}}\\cdot\\text{{s}}$",
        distractors_zh=[
            f"${m * (v_in - v_out)}\\text{{ N}}\\cdot\\text{{s}}$",
            f"${m * v_in}\\text{{ N}}\\cdot\\text{{s}}$",
            f"${m * v_out}\\text{{ N}}\\cdot\\text{{s}}$",
        ],
        distractors_en=[
            f"${m * (v_in - v_out)}\\text{{ N}}\\cdot\\text{{s}}$",
            f"${m * v_in}\\text{{ N}}\\cdot\\text{{s}}$",
            f"${m * v_out}\\text{{ N}}\\cdot\\text{{s}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"Taking rebound direction as positive, $I = m({v_out} - (-{v_in})) = {dp}\\text{{ N}}\\cdot\\text{{s}}$.",
        misc_codes=(
            "hp_momentum_scalar_add",
            "hp_impulse_thm_net_force",
            "hp_vector_sign_unassigned",
        ),
        steps_zh=(
            "第1步，选定墙的法线方向为正，并明确它和反弹方向的关系。",
            "第2步，将两次速度写成带符号的量，求动量的末值减初值。",
            "第3步，由水平冲量与动量变化的关系核对大小及单位。" + solution_zh,
        ),
    )


def _hp_m6_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        solution_zh = r"固定装置施加水平外力，滑块的水平动量在变而斜劈不动。固定处无位移，斜面对滑块的支持力垂直于瞬时速度，二者做功均为零，机械能守恒。"
        return kc_spec(
            stem_zh=r"水平地面上的光滑斜劈被固定住，滑块沿直斜面从静止下滑。对滑块和斜劈组成的系统，计入重力势能，不计空气阻力。下滑时，水平动量和机械能各是否守恒？",
            correct_zh=r"水平动量不守恒，机械能守恒",
            distractors_zh=[r"两者都守恒", r"两者都不守恒", r"水平动量守恒，机械能不守恒"],
            explanation_zh=solution_zh,
            stem_en=r"A smooth straight wedge is clamped to the floor and a block slides down it from rest. For the block and wedge, include gravitational potential energy and ignore drag. Are horizontal momentum and mechanical energy conserved?",
            correct_en=r"Only mechanical energy is conserved",
            distractors_en=[
                r"Both are conserved",
                r"Neither is conserved",
                r"Only horizontal momentum is conserved",
            ],
            explanation_en=r"The clamp supplies external horizontal impulse as the block gains horizontal momentum. The clamped point has no displacement and the normal does no work on the sliding block. Mechanical energy is conserved.",
            misc_codes=(
                "hp_sys_mom_dir_component_miss",
                "hp_work_angle_cos_omitted",
                "hp_energy_conserv_noncons",
            ),
            steps_zh=(
                "第1步，以滑块和斜劈整体为系统，找出地面及固定装置施加的外力。",
                "第2步，比较斜劈能运动和被固定时系统的水平冲量。",
                "第3步，辨别支持力有无做功以及重力势能是否已经计入。" + solution_zh,
            ),
        )
    solution_zh = "系统水平不受外力故水平动量守恒；竖直方向 $m$ 有向下加速度使地面对斜面体的支持力小于总重，合外力不为零故竖直动量不守恒；地面支持力不做功，斜面与滑块间两支持力做功之和为零，故机械能守恒。"
    return kc_spec(
        stem_zh="光滑水平面上放着一个倾角 $0<\\theta<90^\\circ$ 的静止光滑直斜面体 $M$，小滑块 $m$ 从斜面体顶端由静止下滑（斜面体可自由水平平动，不计空气阻力，计入重力势能）。在此下滑过程中，对「$M$ 与 $m$ 组成的系统」而言：",
        stem_en="A block $m$ slides from rest down a straight frictionless wedge $M$ of acute inclination, initially at rest and free to translate on a frictionless floor. Include gravitational potential energy and neglect drag. For the $(M+m)$ system:",
        correct_zh="水平方向动量守恒，系统总机械能守恒",
        correct_en="Horizontal momentum and total mechanical energy are conserved",
        distractors_zh=[
            "系统总动量在水平和竖直方向均严格守恒",
            "水平方向动量不守恒，只有系统机械能守恒",
            "系统动量守恒但机械能因支持力做功而减少",
        ],
        distractors_en=[
            "Total momentum is conserved in both horizontal and vertical directions",
            "Horizontal momentum is not conserved while mechanical energy is",
            "Total momentum is conserved but work by the normal forces decreases mechanical energy",
        ],
        explanation_zh=solution_zh,
        explanation_en="No external horizontal force acts, so $P_x$ is conserved, while the floor force $N<(M+m)g$ leaves a net downward force that changes $P_y$. The floor does no work and the two contact forces do zero total work. Mechanical energy is conserved.",
        misc_codes=(
            "hp_sys_mom_dir_component_miss",
            "hp_fbd_missing_force",
            "hp_energy_conserv_noncons",
        ),
        steps_zh=(
            "第1步，对斜面体和滑块整体画外力图。",
            "第2步，将水平、竖直两个方向的外力分别合成。",
            "第3步，核对地面支持力和两个接触力分别对系统做多少总功。" + solution_zh,
        ),
    )


def _hp_m6_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    v1 = rng.choice([6, 8, 10])
    if unseen:
        solution_zh = r"一维弹性正碰满足动量守恒、分离速率等于接近速率。等质量时两球交换速度，A 得到 B 的初速度。"
        return kc_spec(
            stem_zh=rf"光滑水平轨道上，等质量的 A、B 两球相向做一维弹性正碰。取向右为正，碰前 A 的速度为 +{v1} m/s，B 的速度为 −{v1 // 2} m/s。碰后 A 的速度是多少？",
            correct_zh=rf"−{v1 // 2} m/s",
            distractors_zh=[rf"+{v1 // 2} m/s", r"0 m/s", rf"+{v1 / 4:g} m/s"],
            explanation_zh=solution_zh,
            stem_en=rf"Equal masses A and B collide head-on elastically on a frictionless level track. With right positive, their initial velocities are +{v1} m/s and −{v1 // 2} m/s. Find the final velocity of A.",
            correct_en=rf"−{v1 // 2} m/s",
            distractors_en=[rf"+{v1 // 2} m/s", r"0 m/s", rf"+{v1 / 4:g} m/s"],
            explanation_en=r"Momentum is conserved and the separation speed equals the approach speed. Equal masses exchange velocities, so A takes B's incoming velocity.",
            misc_codes=(
                "hp_vector_sign_unassigned",
                "hp_elastic_mass_ratio_rebound",
                "hp_inelastic_loss_err",
            ),
            steps_zh=(
                "第1步，把碰前两球的速度代数值填入动量式。",
                "第2步，利用弹性正碰前后相对速度的关系联立求解。",
                "第3步，核对质量和碰后速度的符号，检查两球是否分开。" + solution_zh,
            ),
        )
    solution_zh = "质量相等的两物体发生一维弹性碰撞时动量守恒且动能守恒，结果是两物体交换速度。"
    return kc_spec(
        stem_zh=f"光滑水平面上质量相等的两小球 $A$、$B$，球 $A$ 以 $v_0 = {v1}\\text{{ m/s}}$ 正碰静止的球 $B$ 并发生弹性碰撞。取 A 碰前速度方向为正，碰后 $A$、$B$ 的速度分别为：",
        stem_en=f"Two equal-mass balls undergo an elastic head-on collision on a smooth horizontal track: $A$ moves at ${v1}\\text{{ m/s}}$ into stationary $B$. With the incoming direction positive, final velocities of $A$ and $B$:",
        correct_zh=f"$v_A = 0,\\; v_B = {v1}\\text{{ m/s}}$",
        correct_en=f"$v_A = 0,\\; v_B = {v1}\\text{{ m/s}}$",
        distractors_zh=[
            f"$v_A = {v1 // 2}\\text{{ m/s}},\\; v_B = {v1 // 2}\\text{{ m/s}}$",
            f"$v_A = -{v1}\\text{{ m/s}},\\; v_B = 0$",
            f"$v_A = {v1 // 2}\\text{{ m/s}},\\; v_B = {v1}\\text{{ m/s}}$",
        ],
        distractors_en=[
            f"$v_A = {v1 // 2}\\text{{ m/s}},\\; v_B = {v1 // 2}\\text{{ m/s}}$",
            f"$v_A = -{v1}\\text{{ m/s}},\\; v_B = 0$",
            f"$v_A = {v1 // 2}\\text{{ m/s}},\\; v_B = {v1}\\text{{ m/s}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en="Equal-mass 1D elastic collisions exchange velocities, leaving $A$ at rest and $B$ at $v_0$.",
        misc_codes=(
            "hp_inelastic_loss_err",
            "hp_elastic_mass_ratio_rebound",
            "hp_momentum_scalar_add",
        ),
        steps_zh=(
            "第1步，用一条带正方向的直线表示两球的运动。",
            "第2步，同时列动量和动能守恒式。",
            "第3步，判定分离条件后，核对两球分别得到的速度。" + solution_zh,
        ),
    )


def _hp_m6_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    m = rng.choice([2, 3])
    v0 = rng.choice([4, 6])
    loss = m * v0 * v0 // 4
    if unseen:
        solution_zh = rf"碰前两车动量等大反向，碰后共同速度为零。动能损失等于两车初动能之和，即 {6 * m * v0 * v0} J。"
        return kc_spec(
            stem_zh=rf"在光滑水平直轨上，质量为 {m} kg、{m * 3} kg 的两车相向而行，速度依次为 +{3 * v0} m/s 和 −{v0} m/s，碰后粘在一起。损失的动能是多少？",
            correct_zh=rf"{6 * m * v0 * v0} J",
            distractors_zh=[r"0 J", rf"{m * 9 * v0 * v0 // 2} J", rf"{m * 3 * v0 * v0 // 2} J"],
            explanation_zh=solution_zh,
            stem_en=rf"On a smooth, level track carts of {m} kg and {m * 3} kg approach at +{3 * v0} and −{v0} m/s and stick together. How much kinetic energy is lost?",
            correct_en=rf"{6 * m * v0 * v0} J",
            distractors_en=[r"0 J", rf"{m * 9 * v0 * v0 // 2} J", rf"{m * 3 * v0 * v0 // 2} J"],
            explanation_en=rf"The incoming momenta cancel. The joined carts stop and lose the sum of both initial kinetic energies, {6 * m * v0 * v0} J.",
            misc_codes=("hp_inelastic_loss_err", "hp_momentum_scalar_add", "formula_misapplied"),
            steps_zh=(
                "第1步，固定同一个正方向，分别求两车初动量。",
                "第2步，由碰后粘连的条件求共同速度。",
                "第3步，把两辆车的动能都计入，比较碰撞前后总动能。" + solution_zh,
            ),
        )
    solution_zh = f"动量守恒得共速 $v = \\frac{{{v0}}}{{2}} = {v0 // 2}\\text{{ m/s}}$；损失的动能 $-\\Delta E_k = \\frac{{1}}{{2}}m v_0^2 - \\frac{{1}}{{2}}(2m)v^2 = {loss}\\text{{ J}}$。"
    return kc_spec(
        stem_zh=f"光滑水平面上质量均为 ${m}\\text{{ kg}}$ 的两滑块，$A$ 以 ${v0}\\text{{ m/s}}$ 撞上静止的 $B$ 后粘在一起运动，碰撞前后的高度相同，忽略转动和弹性势能，损失的机械能为：",
        stem_en=f"Two ${m}\\text{{ kg}}$ gliders on a level frictionless track stick together after $A$ (at ${v0}\\text{{ m/s}}$) hits stationary $B$. Ignoring rotation and stored elastic energy, find the mechanical energy lost:",
        correct_zh=f"${loss}\\text{{ J}}$",
        correct_en=f"${loss}\\text{{ J}}$",
        distractors_zh=[
            f"${2 * loss}\\text{{ J}}$",
            "$0\\text{ J}$",
            f"${loss / 2:g}\\text{{ J}}$",
        ],
        distractors_en=[
            f"${2 * loss}\\text{{ J}}$",
            "$0\\text{ J}$",
            f"${loss / 2:g}\\text{{ J}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"Common speed $v = v_0/2 = {v0 // 2}\\text{{ m/s}}$; kinetic energy lost is $\\frac{{1}}{{4}}mv_0^2 = {loss}\\text{{ J}}$.",
        misc_codes=("formula_misapplied", "hp_inelastic_loss_err", "hp_kinetic_thm_frame_err"),
        steps_zh=(
            "第1步，取入射方向为正，用两物体总动量求共同速度。",
            "第2步，分别求碰前与碰后的总动能。",
            "第3步，检查相对运动是否消失，再算损失的能量。" + solution_zh,
        ),
    )


def _hp_m6_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    m_boat = rng.choice([80, 100, 120])
    m_person = rng.choice([40, 60])
    l_boat = rng.choice([3, 6])
    x_boat = Fraction(m_person * l_boat, m_person + m_boat)
    if unseen:
        solution_zh = rf"水平质心位置不动。车向左退 ${fmt_frac(x_boat)}\,\mathrm{{m}}$，机器人相对地面的位移是从 {l_boat} m 中减去这段退距。"
        return kc_spec(
            stem_zh=rf"一辆 {m_boat} kg 平板车与车上 {m_person} kg 小机器人起初相对地面静止。机器人沿车板向右爬 {l_boat} m（相对车板），车只作水平平动，将机器人视为质点，不计水平外力。机器人相对地面的位移大小是多少？",
            correct_zh=rf"${fmt_frac(l_boat - x_boat)}\,\mathrm{{m}}$",
            distractors_zh=[
                rf"${fmt_frac(x_boat)}\,\mathrm{{m}}$",
                rf"{l_boat} m",
                rf"${fmt_frac(l_boat + x_boat)}\,\mathrm{{m}}$",
            ],
            explanation_zh=solution_zh,
            stem_en=rf"A {m_boat} kg platform and a {m_person} kg robot on it are at rest. The platform translates horizontally and the robot is modelled as a particle. The robot travels {l_boat} m right relative to the platform, with no horizontal external force. Find the robot's displacement magnitude relative to the ground.",
            correct_en=rf"${fmt_frac(l_boat - x_boat)}\,\mathrm{{m}}$",
            distractors_en=[
                rf"${fmt_frac(x_boat)}\,\mathrm{{m}}$",
                rf"{l_boat} m",
                rf"${fmt_frac(l_boat + x_boat)}\,\mathrm{{m}}$",
            ],
            explanation_en=rf"The horizontal centre of mass stays fixed. The platform goes ${fmt_frac(x_boat)}\,\mathrm{{m}}$ left. Subtract that shift from {l_boat} m to obtain the ground displacement.",
            misc_codes=(
                "hp_boat_person_ground_rel_mix",
                "hp_particle_model_ref_err",
                "hp_vector_sign_unassigned",
            ),
            steps_zh=(
                "第1步，用箭头画出机器人相对车板的位移和车的对地位移。",
                "第2步，用质心位置的变化检查两者对地位移的方向与大小。",
                "第3步，利用相对位移关系求机器人对地位移，检验结果是否合理。" + solution_zh,
            ),
        )
    solution_zh = f"人船模型水平动量守恒：$M x_{{\\text{{船}}}} = m (L - x_{{\\text{{船}}}})$，解得 $x_{{\\text{{船}}}} = \\frac{{mL}}{{M+m}} = {fmt_frac(x_boat)}\\text{{ m}}$。"
    return kc_spec(
        stem_zh=f"长 $L={l_boat}\\text{{ m}}$、质量 $M={m_boat}\\text{{ kg}}$ 的小船静止在平静水面上（忽略水平外力，小船只沿水平方向平动，人视为质点），质量 $m={m_person}\\text{{ kg}}$ 的人从船头走到船尾，则船相对地面水平位移的大小为：",
        stem_en=f"A ${m_person}\\text{{ kg}}$ person starts at rest and walks from bow to stern of an initially stationary ${m_boat}\\text{{ kg}}$, ${l_boat}\\text{{ m}}$-long boat (horizontal translation only, no horizontal external force, person treated as a particle). Magnitude of boat displacement:",
        correct_zh=f"${fmt_frac(x_boat)}\\text{{ m}}$",
        correct_en=f"${fmt_frac(x_boat)}\\text{{ m}}$",
        distractors_zh=[
            f"${fmt_frac(Fraction(m_boat * l_boat, m_person + m_boat))}\\text{{ m}}$",
            f"${fmt_frac(Fraction(l_boat, 2))}\\text{{ m}}$",
            f"${l_boat}\\text{{ m}}$",
        ],
        distractors_en=[
            f"${fmt_frac(Fraction(m_boat * l_boat, m_person + m_boat))}\\text{{ m}}$",
            f"${fmt_frac(Fraction(l_boat, 2))}\\text{{ m}}$",
            f"${l_boat}\\text{{ m}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"Zero net horizontal momentum gives $M x_b = m(L - x_b) \\implies x_b = \\frac{{mL}}{{M+m}} = {fmt_frac(x_boat)}\\text{{ m}}$.",
        misc_codes=(
            "hp_boat_person_ground_rel_mix",
            "formula_misapplied",
            "hp_particle_model_ref_err",
        ),
        steps_zh=(
            "第1步，相对地面分别标出人、船的位移。",
            "第2步，用总水平动量为零写出两者对地位移的关系。",
            "第3步，再利用人相对船走过的距离，核对所求对象。" + solution_zh,
        ),
    )


def _hp_m7_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    f0 = rng.choice([12, 16, 20])
    f_new = f0 // 4
    if unseen:
        solution_zh = r"改变一个电荷的符号后两者相吸。电荷量乘积的绝对值加倍而距离平方变为四倍，力的大小减半。"
        return kc_spec(
            stem_zh=rf"真空中两个同号点电荷原先相斥，力的大小为 {f0} N。把其中一个的电荷量改为原来的 −2 倍，并把间距增至原来的 2 倍，另一电荷不变。相互作用变为什么？",
            correct_zh=rf"吸引，{f0 // 2} N",
            distractors_zh=[rf"排斥，{f0 // 2} N", rf"吸引，{f_new} N", rf"吸引，{f0} N"],
            explanation_zh=solution_zh,
            stem_en=rf"Two like point charges in vacuum repel with {f0} N. Multiply one charge by −2 and double their separation, leaving the other charge unchanged. What is the new interaction?",
            correct_en=rf"Attraction, {f0 // 2} N",
            distractors_en=[
                rf"Repulsion, {f0 // 2} N",
                rf"Attraction, {f_new} N",
                rf"Attraction, {f0} N",
            ],
            explanation_en=r"Reversing one sign gives attraction. The magnitude of the charge product doubles and the squared distance quadruples, halving the force.",
            misc_codes=(
                "hp_coulomb_field_dir_err",
                "formula_misapplied",
                "domain_boundary_omitted",
            ),
            steps_zh=(
                "第1步，先判断改变后的电荷符号。",
                "第2步，把电荷量乘积的绝对值与间距平方分别作比。",
                "第3步，结合方向和大小描述新的相互作用。" + solution_zh,
            ),
        )
    solution_zh = f"由库仑定律 $F = k\\frac{{|q_1 q_2|}}{{r^2}}$，距离加倍使力变为原来的 $1/4$，即 ${f0}/4 = {f_new}\\text{{ N}}$。"
    return kc_spec(
        stem_zh=f"真空中两个点电荷相距 $r$ 时库仑力大小为 $F = {f0}\\text{{ N}}$。若保持两电荷带电量不变，将距离增大到 $2r$，则库仑力大小变为：",
        stem_en=f"Two point charges in vacuum exert ${f0}\\text{{ N}}$ at distance $r$. At fixed charges, if separation doubles to $2r$, the Coulomb force becomes:",
        correct_zh=f"${f_new}\\text{{ N}}$",
        correct_en=f"${f_new}\\text{{ N}}$",
        distractors_zh=[
            f"${f0 // 2}\\text{{ N}}$",
            f"${f0 * 4}\\text{{ N}}$",
            f"${f0 * 2}\\text{{ N}}$",
        ],
        distractors_en=[
            f"${f0 // 2}\\text{{ N}}$",
            f"${f0 * 4}\\text{{ N}}$",
            f"${f0 * 2}\\text{{ N}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"Coulomb's law varies as $1/r^2$, so doubling $r$ quarters the force to ${f_new}\\text{{ N}}$.",
        misc_codes=("formula_misapplied", "hp_coulomb_field_dir_err", "domain_boundary_omitted"),
        steps_zh=(
            "第1步，确定求的是相互作用力的大小。",
            "第2步，写出改变间距前后的力之比。",
            "第3步，约去不变的因子，检查远离时力的变化趋势。" + solution_zh,
        ),
    )


def _hp_m7_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    e_field = rng.choice([200, 400, 800])
    d_cm = rng.choice([4, 8, 12])
    u_ab = round(e_field * (d_cm / 100.0) * 0.5, 1)
    if unseen:
        solution_zh = (
            rf"向北与场强垂直，不改变电势。向西逆着电场，B 点电势高 {u_ab:g} V，故 $U_{{AB}}<0$。"
        )
        return kc_spec(
            stem_zh=rf"匀强电场强度为 {e_field} V/m，方向向东。由 A 向北走 {d_cm} cm，再向西走 {d_cm // 2} cm 到 B。求电势差 $U_{{AB}}$。",
            correct_zh=rf"−{u_ab:g} V",
            distractors_zh=[rf"+{u_ab:g} V", rf"−{u_ab * 3:g} V", r"0 V"],
            explanation_zh=solution_zh,
            stem_en=rf"A uniform field of {e_field} V/m points east. From A, go {d_cm} cm north then {d_cm // 2} cm west to B. Find $U_{{AB}}$.",
            correct_en=rf"−{u_ab:g} V",
            distractors_en=[rf"+{u_ab:g} V", rf"−{u_ab * 3:g} V", r"0 V"],
            explanation_en=rf"The northward leg is equipotential. Going west against the field raises the potential by {u_ab:g} V, hence $U_{{AB}}<0$.",
            misc_codes=("sign_inversion", "hp_efield_u_ed_proj_err", "hp_equipotential_perp_miss"),
            steps_zh=(
                "第1步，画出向东的场强和两段位移。",
                "第2步，分别写出每一段位移在场强方向的有向投影。",
                "第3步，叠加两段的电势差，检查下标顺序。" + solution_zh,
            ),
        )
    solution_zh = f"$U = Ed$ 中 $d$ 为位移沿电场方向的有向投影：$d = {d_cm / 100:g}\\cos 60^\\circ\\,\\mathrm{{m}}$，故 $U_{{AB}} = {u_ab:g}\\text{{ V}}$。"
    return kc_spec(
        stem_zh=f"匀强电场场强 $E = {e_field}\\text{{ V/m}}$，$A$、$B$ 两点相距 ${d_cm}\\text{{ cm}}$ 且从 $A$ 指向 $B$ 的方向与电场方向夹角为 $60^\\circ$，则电势差 $U_{{AB}}$ 为：",
        stem_en=f"In uniform field $E={e_field}\\text{{ V/m}}$, points $A, B$ are ${d_cm}\\text{{ cm}}$ apart. The displacement from $A$ to $B$ is at $60^\\circ$ to the field. Potential difference $U_{{AB}}$:",
        correct_zh=f"${u_ab:g}\\text{{ V}}$",
        correct_en=f"${u_ab:g}\\text{{ V}}$",
        distractors_zh=[
            f"${round(e_field * d_cm / 100.0, 1):g}\\text{{ V}}$",
            f"${100 * u_ab:g}\\text{{ V}}$",
            f"${-u_ab:g}\\text{{ V}}$",
        ],
        distractors_en=[
            f"${round(e_field * d_cm / 100.0, 1):g}\\text{{ V}}$",
            f"${100 * u_ab:g}\\text{{ V}}$",
            f"${-u_ab:g}\\text{{ V}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"$U_{{AB}} = E|AB|\\cos 60^\\circ = {e_field}({d_cm / 100:g})(0.5) = {u_ab:g}\\text{{ V}}$.",
        misc_codes=("hp_efield_u_ed_proj_err", "hp_si_base_unit_mix", "sign_inversion"),
        steps_zh=(
            "第1步，确定 A 到 B 的位移与场强的夹角。",
            "第2步，把位移换算到米，再求在电场方向的投影。",
            "第3步，计算 A 点电势减去 B 点电势，核对正负。" + solution_zh,
        ),
    )


def _hp_m7_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        solution_zh = (
            r"电源维持电压。增大间距使 $C=\varepsilon_0 S/d$ 减半，故 $Q=CU$ 和 $E=U/d$ 都减半。"
        )
        return kc_spec(
            stem_zh=r"理想平行板真空电容器始终接非零恒压源，板间距增至原来的 2 倍，正对面积不变，忽略边缘效应。正极板电荷量和板间场强大小如何变化？",
            correct_zh=r"电荷量减半，场强减半",
            distractors_zh=[
                r"电荷量不变，场强不变",
                r"电荷量减半，场强不变",
                r"电荷量加倍，场强减半",
            ],
            explanation_zh=solution_zh,
            stem_en=r"A vacuum parallel-plate capacitor remains connected to a nonzero constant voltage source. Double the gap at fixed overlap, neglecting fringing. How do the positive plate charge and field magnitude change?",
            correct_en=r"Both halve",
            distractors_en=[
                r"Both stay fixed",
                r"Charge halves, field stays fixed",
                r"Charge doubles, field halves",
            ],
            explanation_en=r"The source holds voltage constant. Doubling the gap halves $C=\varepsilon_0 S/d$, so $Q=CU$ and $E=U/d$ both halve.",
            misc_codes=("hp_cap_const_q_vs_u", "hp_efield_u_ed_proj_err", "formula_misapplied"),
            steps_zh=(
                "第1步，确认改变间距时电源维持的是哪一个量。",
                "第2步，求新旧电容的比值，推断极板所带电荷量的变化。",
                "第3步，独立计算板间场强的比值，核对两项结果。" + solution_zh,
            ),
        )
    solution_zh = "由 $C = \\frac{\\varepsilon_0 S}{d}$ 知 $d$ 增大则 $C$ 减小；$Q$ 不变时 $E = \\frac{U}{d} = \\frac{Q}{Cd} = \\frac{Q}{\\varepsilon_0 S}$ 与 $d$ 无关，保持不变。"
    return kc_spec(
        stem_zh="真空平行板电容器充电后与电源断开，忽略漏电及边缘效应，正对面积不变。若将两极板间距离 $d$ 增大，则电容 $C$ 与板间电场强度 $E$ 的变化是：",
        stem_en="A vacuum parallel-plate capacitor is charged and disconnected. Neglect leakage and fringing and keep the overlap fixed. Increasing plate separation $d$ affects $C$ and field $E$ as:",
        correct_zh="$C$ 减小，$E$ 保持不变",
        correct_en="$C$ decreases, $E$ stays unchanged",
        distractors_zh=["$C$ 减小，$E$ 也减小", "$C$ 增大，$E$ 保持不变", "$C$ 减小，$E$ 却增大"],
        distractors_en=[
            "$C$ decreases, $E$ also decreases",
            "$C$ increases, $E$ stays unchanged",
            "$C$ decreases, $E$ increases",
        ],
        explanation_zh=solution_zh,
        explanation_en="Larger $d$ lowers $C = \\varepsilon_0 A/d$, while with fixed $Q$, $E = \\sigma/\\varepsilon_0$ is independent of $d$.",
        misc_codes=("hp_cap_const_q_vs_u", "formula_misapplied", "hp_efield_u_ed_proj_err"),
        steps_zh=(
            "第1步，根据电容器与外电路的连接状态确定不变量。",
            "第2步，分别写出间距变化时电容和板间电压的关系。",
            "第3步，从电压和间距求场强，再用极板面电荷密度复核。" + solution_zh,
        ),
    )


def _hp_m7_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    e_val = rng.choice([6, 9, 12])
    r_ext = rng.choice([3, 4, 5])
    r_int = rng.choice([1, 2])
    cur = Fraction(e_val, r_ext + r_int)
    if unseen:
        solution_zh = rf"开路电压等于电动势。用它除以电流得内外总电阻 {r_ext + r_int} Ω，再减去负载电阻得 {r_int} Ω。"
        return kc_spec(
            stem_zh=rf"电源开路电压为 {e_val} V。接通阻值 {r_ext} Ω 的负载，理想电流表读数为 ${fmt_frac(cur)}\,\mathrm{{A}}$。若电动势和内阻恒定，电源内阻多大？",
            correct_zh=rf"{r_int} Ω",
            distractors_zh=[rf"{r_ext + r_int} Ω", r"0 Ω", rf"{r_ext} Ω"],
            explanation_zh=solution_zh,
            stem_en=rf"A source reads {e_val} V on open circuit. A {r_ext} Ω load draws ${fmt_frac(cur)}\,\mathrm{{A}}$ on an ideal ammeter. With constant emf and internal resistance, find the internal resistance.",
            correct_en=rf"{r_int} Ω",
            distractors_en=[rf"{r_ext + r_int} Ω", r"0 Ω", rf"{r_ext} Ω"],
            explanation_en=rf"Open circuit voltage equals emf. Divide it by the current for total resistance {r_ext + r_int} Ω. Subtracting the load leaves {r_int} Ω.",
            misc_codes=(
                "hp_circuit_series_parallel_eq_err",
                "hp_internal_res_omitted",
                "hp_exp_er_sys_bias_dir",
            ),
            steps_zh=(
                "第1步，区分电源的开路电压和接入负载后的端电压。",
                "第2步，利用已知电流求内外电阻的总值。",
                "第3步，分离出内阻并检查两个电压之差。" + solution_zh,
            ),
        )
    solution_zh = f"由闭合电路欧姆定律 $I = \\frac{{E}}{{R + r}} = \\frac{{{e_val}}}{{{r_ext}+{r_int}}} = {fmt_frac(cur)}\\text{{ A}}$。"
    return kc_spec(
        stem_zh=f"电源电动势 $E = {e_val}\\text{{ V}}$、内阻 $r = {r_int}\\,\\Omega$，外接定值电阻 $R = {r_ext}\\,\\Omega$，闭合电路总电流 $I$ 为：",
        stem_en=f"A battery with $E={e_val}\\text{{ V}}, r={r_int}\\,\\Omega$ drives external $R={r_ext}\\,\\Omega$. Circuit current $I$:",
        correct_zh=f"${fmt_frac(cur)}\\text{{ A}}$",
        correct_en=f"${fmt_frac(cur)}\\text{{ A}}$",
        distractors_zh=[
            f"${fmt_frac(Fraction(e_val, r_ext))}\\text{{ A}}$",
            f"${fmt_frac(Fraction(e_val, r_int))}\\text{{ A}}$",
            f"${e_val * (r_ext + r_int)}\\text{{ A}}$",
        ],
        distractors_en=[
            f"${fmt_frac(Fraction(e_val, r_ext))}\\text{{ A}}$",
            f"${fmt_frac(Fraction(e_val, r_int))}\\text{{ A}}$",
            f"${e_val * (r_ext + r_int)}\\text{{ A}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"Closed-circuit Ohm's law: $I = E/(R+r) = {fmt_frac(cur)}\\text{{ A}}$.",
        misc_codes=(
            "hp_internal_res_omitted",
            "hp_circuit_series_parallel_eq_err",
            "formula_misapplied",
        ),
        steps_zh=(
            "第1步，画出含电源内阻的完整回路。",
            "第2步，比较通过内外电阻的电流并求总电阻。",
            "第3步，从电动势求电流，再检查内外电压降之和。" + solution_zh,
        ),
    )


def _hp_m7_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    e_val = rng.choice([6, 12])
    r_int = rng.choice([2, 3])
    p_max = Fraction(e_val * e_val, 4 * r_int)
    if unseen:
        low, high = rng.choice([(2, 4), (0.25, 0.75), (0.5, 2), (0.5, 1), (1, 3)])
        left, right = low * r_int, high * r_int
        target = min(right, max(left, r_int))
        # Evaluate the matching point and both ends of the allowed interval.
        other = left if target == right else right
        if target != r_int:
            alternative = r_int
        elif left < target < right:
            alternative = left
        else:
            alternative = left + (right - left) / 4
        wrong = [f"{v:g} Ω" for v in (alternative, other, (left + right) / 2)]
        solution_zh = rf"$P=E^2/(R+2r+r^2/R)$ 在 $0<R<r$ 时随 R 增大而增加，在 $R>r$ 时随 R 增大而减小。将 $r={r_int}\,\Omega$ 与区间两端比较，应取 {target:g} Ω。"
        return kc_spec(
            stem_zh=rf"电源电动势 {e_val} V，内阻 {r_int} Ω。外电阻只能在 {left:g} Ω 到 {right:g} Ω 间连续调节（含端点）。要使外电阻功率最大，应调到多少？",
            correct_zh=rf"{target:g} Ω",
            distractors_zh=wrong,
            explanation_zh=solution_zh,
            stem_en=rf"The emf is {e_val} V and the internal resistance is {r_int} Ω. A load is adjustable only from {left:g} Ω to {right:g} Ω inclusive. What resistance maximizes load power?",
            correct_en=rf"{target:g} Ω",
            distractors_en=list(wrong),
            explanation_en=rf"$P=E^2/(R+2r+r^2/R)$ rises for $0<R<r$ and falls for $R>r$. Comparing $r={r_int}\,\Omega$ with both bounds gives the optimum {target:g} Ω.",
            misc_codes=("domain_boundary_omitted", "hp_internal_res_omitted", "formula_misapplied"),
            steps_zh=(
                "第1步，写出外电阻的可调区间。",
                "第2步，判断不受区间限制时的最佳阻值是否可取。",
                "第3步，比较最佳点与两个端点的功率，核对取值范围。" + solution_zh,
            ),
        )
    solution_zh = f"当外电阻等于内阻 $R = r = {r_int}\\,\\Omega$ 时电源输出功率最大，$P_{{\\max}} = \\frac{{E^2}}{{4r}} = {fmt_frac(p_max)}\\text{{ W}}$。"
    return kc_spec(
        stem_zh=f"电动势 $E = {e_val}\\text{{ V}}$、内阻 $r = {r_int}\\,\\Omega$ 的电源接可在非负范围内连续调节的外电阻 $R$，电源输出功率的最大值及此时 $R$ 的阻值分别是：",
        stem_en=f"Battery $E={e_val}\\text{{ V}}, r={r_int}\\,\\Omega$ feeds a continuously variable load $R\\ge 0$. Maximum output power and optimal $R$:",
        correct_zh=f"${fmt_frac(p_max)}\\text{{ W}}$，$R = {r_int}\\,\\Omega$",
        correct_en=f"${fmt_frac(p_max)}\\text{{ W}}$, $R = {r_int}\\,\\Omega$",
        distractors_zh=[
            f"${fmt_frac(p_max * 2)}\\text{{ W}}$，$R = {r_int}\\,\\Omega$",
            f"${fmt_frac(p_max)}\\text{{ W}}$，$R = {2 * r_int}\\,\\Omega$",
            f"${fmt_frac(p_max * 4)}\\text{{ W}}$，$R = 0\\,\\Omega$",
        ],
        distractors_en=[
            f"${fmt_frac(p_max * 2)}\\text{{ W}}$, $R = {r_int}\\,\\Omega$",
            f"${fmt_frac(p_max)}\\text{{ W}}$, $R = {2 * r_int}\\,\\Omega$",
            f"${fmt_frac(p_max * 4)}\\text{{ W}}$, $R = 0\\,\\Omega$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"Output power peaks at $R = r = {r_int}\\,\\Omega$, giving $P_{{\\max}} = E^2/(4r) = {fmt_frac(p_max)}\\text{{ W}}$.",
        misc_codes=(
            "hp_internal_res_omitted",
            "formula_misapplied",
            "hp_circuit_series_parallel_eq_err",
        ),
        steps_zh=(
            "第1步，先标明输出功率对应哪个电阻。",
            "第2步，写出电流和负载功率关于外电阻的关系。",
            "第3步，求功率的最大值，核对短路和断路极限。" + solution_zh,
        ),
    )


def _hp_m8_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    b_val = rng.choice([0.6, 1.2, 1.8])
    i_val = rng.choice([2, 4])
    l_val = rng.choice([0.5, 2.0])
    f_amp = round(b_val * i_val * l_val, 2)
    if unseen:
        solution_zh = rf"只有垂直于磁场的有效长度对应安培力，$F=BIL\sin30^\circ={f_amp / 2:g}\,\mathrm{{N}}$。"
        return kc_spec(
            stem_zh=rf"长 {l_val} m 的直导线中电流为 {i_val} A，电流方向与 {b_val} T 的匀强磁场成 $30^\circ$，整段在场内。安培力大小是多少？",
            correct_zh=rf"{f_amp / 2:g} N",
            distractors_zh=[rf"{f_amp:g} N", rf"${f_amp / 2:g}\sqrt{{3}}\,\mathrm{{N}}$", r"0 N"],
            explanation_zh=solution_zh,
            stem_en=rf"A straight conductor of length {l_val} m carries {i_val} A at $30^\circ$ to a uniform field of {b_val} T. The full length lies in the field. Find the magnetic force magnitude.",
            correct_en=rf"{f_amp / 2:g} N",
            distractors_en=[rf"{f_amp:g} N", rf"${f_amp / 2:g}\sqrt{{3}}\,\mathrm{{N}}$", r"0 N"],
            explanation_en=rf"Use the component perpendicular to the field. The force is $F=BIL\sin30^\circ={f_amp / 2:g}\,\mathrm{{N}}$.",
            misc_codes=("domain_boundary_omitted", "formula_misapplied", "hp_ampere_lhr_angle_err"),
            steps_zh=(
                "第1步，画出导线和磁场，标明题给的夹角。",
                "第2步，求整段导线在垂直于磁场方向的投影长度。",
                "第3步，将结果和同一根导线平行、垂直磁场时的力比较。" + solution_zh,
            ),
        )
    solution_zh = f"垂直放置 $\\sin 90^\\circ=1$，由安培力公式 $F = BIL = {b_val:g}\\times {i_val}\\times {l_val:g} = {f_amp:g}\\text{{ N}}$。"
    return kc_spec(
        stem_zh=f"长为 $L = {l_val:g}\\text{{ m}}$ 的直导线通有 $I = {i_val}\\text{{ A}}$ 电流，整段垂直放入磁感应强度 $B = {b_val:g}\\text{{ T}}$ 的匀强磁场中，导线所受安培力大小为：",
        stem_en=f"A ${l_val:g}\\text{{ m}}$ wire carrying ${i_val}\\text{{ A}}$ lies entirely in and perpendicular to a ${b_val:g}\\text{{ T}}$ uniform field. Magnetic force magnitude on the wire:",
        correct_zh=f"${f_amp:g}\\text{{ N}}$",
        correct_en=f"${f_amp:g}\\text{{ N}}$",
        distractors_zh=[
            "$0\\text{ N}$",
            f"${round(f_amp * 2, 2):g}\\text{{ N}}$",
            f"${round(b_val * i_val / l_val, 2):g}\\text{{ N}}$",
        ],
        distractors_en=[
            "$0\\text{ N}$",
            f"${round(f_amp * 2, 2):g}\\text{{ N}}$",
            f"${round(b_val * i_val / l_val, 2):g}\\text{{ N}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"With $\\theta=90^\\circ$, $F = BIL = {f_amp:g}\\text{{ N}}$.",
        misc_codes=("hp_ampere_lhr_angle_err", "formula_misapplied", "hp_dim_homogeneity_exp_err"),
        steps_zh=(
            "第1步，确认导线在磁场中的实际长度和电流方向。",
            "第2步，找出电流与磁场的夹角，写出有效长度。",
            "第3步，代入求安培力的大小，核对各量单位。" + solution_zh,
        ),
    )


def _hp_m8_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        solution_zh = r"由 $m v^2/R=\lvert q\rvert vB$ 得半径与磁感应强度大小成反比。磁场反向改变磁场力的偏转方向。"
        return kc_spec(
            stem_zh=r"同一非相对论带电粒子以相同速率先后垂直射入两匀强磁场，只受磁场力。第二个场的方向相反、大小加倍。从同一侧观察轨道平面，轨道半径和回转方向如何变化？",
            correct_zh=r"半径减半，回转方向反转",
            distractors_zh=[
                r"半径加倍，回转方向反转",
                r"半径减半，回转方向不变",
                r"半径不变，回转方向反转",
            ],
            explanation_zh=solution_zh,
            stem_en=r"The same nonrelativistic charged particle enters two uniform magnetic fields at the same speed perpendicular to each. Only magnetic forces act. The second field is reversed and twice as strong. Compare radius and sense of rotation from the same viewpoint.",
            correct_en=r"Half the radius, opposite rotation",
            distractors_en=[
                r"Double the radius, opposite rotation",
                r"Half the radius, same rotation",
                r"Same radius, opposite rotation",
            ],
            explanation_en=r"Since $m v^2/R=\lvert q\rvert vB$, doubling the field magnitude halves the radius. Reversing the field reverses the sense of bending.",
            misc_codes=(
                "hp_mag_circle_center_geom_err",
                "hp_ampere_lhr_angle_err",
                "formula_misapplied",
            ),
            steps_zh=(
                "第1步，从同一侧观察两次运动，明确电荷符号是否改变。",
                "第2步，只用磁感应强度的大小比较轨道半径。",
                "第3步，再用磁场方向和电荷符号判断回转方向。" + solution_zh,
            ),
        )
    solution_zh = "由 $R = \\frac{mv}{|q|B}$ 知 $R$ 与 $v$ 成正比（加倍）；周期 $T = \\frac{2\\pi m}{|q|B}$ 与速度 $v$ 无关，保持不变。"
    return kc_spec(
        stem_zh="非相对论带电粒子仅受磁场力，垂直射入匀强磁场做匀速圆周运动。若在非相对论范围内仅将粒子入射速率 $v$ 增大为原来的 $2$ 倍，则轨道半径 $R$ 和运动周期 $T$ 如何变化？",
        stem_en="A nonrelativistic charge moves perpendicular to a uniform magnetic field and feels no other force. If the entry speed $v$ doubles within this regime, how do radius $R$ and period $T$ change?",
        correct_zh="$R$ 变为原来 $2$ 倍，$T$ 保持不变",
        correct_en="$R$ doubles, $T$ stays unchanged",
        distractors_zh=[
            "$R$ 变为原来 $2$ 倍，$T$ 也变为 $2$ 倍",
            "$R$ 变为原来 $2$ 倍，$T$ 变为原来 $1/2$",
            "$R$ 变为原来 $4$ 倍，$T$ 保持不变",
        ],
        distractors_en=[
            "$R$ doubles, $T$ also doubles",
            "$R$ doubles, $T$ is halved",
            "$R$ quadruples, $T$ stays unchanged",
        ],
        explanation_zh=solution_zh,
        explanation_en="$R = mv/(|q|B)$ doubles with $v$, while $T = 2\\pi m/(|q|B)$ is independent of $v$.",
        misc_codes=(
            "formula_misapplied",
            "domain_boundary_omitted",
            "hp_mag_circle_center_geom_err",
        ),
        steps_zh=(
            "第1步，写出磁场力充当向心力的条件。",
            "第2步，分别列半径、周长和运动周期的关系。",
            "第3步，比较改变速率前后的半径和周期，检查有没有重复计入速率变化。" + solution_zh,
        ),
    )


def _hp_m8_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        solution_zh = r"与磁场反平行时垂直分速度为零，磁场力也为零，速度大小和方向都不变。"
        return kc_spec(
            stem_zh=r"带电粒子以非零初速度沿匀强磁场的反方向射入，只受磁场作用。不考虑重力，之后如何运动？",
            correct_zh=r"保持原速度做匀速直线运动",
            distractors_zh=[
                r"沿原方向减速至静止",
                r"立即转成匀速圆周运动",
                r"绕磁场方向做半径非零的螺旋运动",
            ],
            explanation_zh=solution_zh,
            stem_en=r"A charged particle enters a uniform magnetic field with nonzero velocity antiparallel to the field. No other force acts. How does it move?",
            correct_en=r"Straight ahead with unchanged velocity",
            distractors_en=[
                r"Slows to rest on a straight path",
                r"Immediately enters a circle at fixed speed",
                r"Follows a helix of nonzero radius",
            ],
            explanation_en=r"An antiparallel velocity has no perpendicular component. The magnetic force is zero, so neither speed nor direction changes.",
            misc_codes=(
                "hp_lorentz_work_nonzero",
                "hp_mag_circle_center_geom_err",
                "domain_boundary_omitted",
            ),
            steps_zh=(
                "第1步，明确反平行时速度和磁场之间的夹角。",
                "第2步，计算垂直于磁场的速度分量，检查磁场力。",
                "第3步，同时检查速度方向和大小能否改变。" + solution_zh,
            ),
        )
    solution_zh = "洛伦兹力 $\\vec{F} = q\\vec{v}\\times\\vec{B}$ 与瞬时速度 $\\vec{v}$ 垂直，因此功率 $\\vec{F}\\cdot\\vec{v} = 0$，只改方向不改速率。"
    return kc_spec(
        stem_zh="带电粒子斜射入匀强磁场（沿场和垂直于场的速度分量均非零），只受磁场力。关于磁场中的洛伦兹力对运动电荷做功及速度变化的影响，下列说法正确的是：",
        stem_en="A charge enters a uniform magnetic field obliquely and no other force acts. How does the magnetic force affect a moving charge's velocity and kinetic energy?",
        correct_zh="洛伦兹力对电荷不做功，只改变速度方向",
        correct_en="Magnetic Lorentz force does zero work and only changes velocity direction",
        distractors_zh=[
            "洛伦兹力对正电荷做正功，增大粒子动能",
            "洛伦兹力对负电荷做负功，减小粒子速率",
            "洛伦兹力大小随速度方向偏转而单调增大",
        ],
        distractors_en=[
            "It does positive work on positive charges, increasing speed",
            "It does negative work on negative charges, slowing them",
            "Its magnitude grows as the particle curves",
        ],
        explanation_zh=solution_zh,
        explanation_en="Because $q\\vec{v}\\times\\vec{B}$ is perpendicular to $\\vec{v}$, power is zero and speed stays constant.",
        misc_codes=(
            "hp_lorentz_work_nonzero",
            "hp_work_angle_cos_omitted",
            "hp_ampere_lhr_angle_err",
        ),
        steps_zh=(
            "第1步，把斜向速度分解为沿磁场和垂直于磁场的两部分。",
            "第2步，判断磁场力和瞬时速度的夹角。",
            "第3步，由瞬时功率检查动能变化，再分析方向偏转。" + solution_zh,
        ),
    )


def _hp_m8_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    n_turns = rng.choice([20, 50, 100])
    dphi = rng.choice([2, 3, 4])
    emf = n_turns * dphi
    if unseen:
        inverse_time = rng.choice([2, 4, 5])
        duration = 1 / inverse_time
        solution_zh = rf"磁通链已是各匝磁通之和。直接用磁通链的变化量除以时间，得 {dphi * inverse_time} V，再乘匝数会重复计算。"
        return kc_spec(
            stem_zh=rf"{n_turns} 匝线圈各匝穿过相同磁通。仪器给出的整组磁通链在 {duration:.2f} s 内均匀增加 {dphi} Wb（已计入匝数）。感应电动势大小是多少？",
            correct_zh=rf"{dphi * inverse_time} V",
            distractors_zh=[
                rf"{emf * inverse_time} V",
                rf"{dphi} V",
                rf"${fmt_frac(Fraction(inverse_time * dphi, n_turns))}\,\mathrm{{V}}$",
            ],
            explanation_zh=solution_zh,
            stem_en=rf"The total flux linkage of a {n_turns}-turn coil increases uniformly by {dphi} Wb in {duration:.2f} s. This reading already includes every turn. Find the induced emf magnitude.",
            correct_en=rf"{dphi * inverse_time} V",
            distractors_en=[
                rf"{emf * inverse_time} V",
                rf"{dphi} V",
                rf"${fmt_frac(Fraction(inverse_time * dphi, n_turns))}\,\mathrm{{V}}$",
            ],
            explanation_en=rf"Flux linkage already sums all turns. Divide the change by elapsed time to obtain {dphi * inverse_time} V without counting turns again.",
            misc_codes=(
                "hp_faraday_turns_n_drop",
                "formula_misapplied",
                "hp_flux_area_proj_angle_err",
            ),
            steps_zh=(
                "第1步，辨认仪器记录的量，明确其中是否已经包含匝数。",
                "第2步，找出读数改变量与所用时间。",
                "第3步，根据整组线圈的磁通链变化率求电动势大小。" + solution_zh,
            ),
        )
    solution_zh = f"由法拉第电磁感应定律 $E = N\\left|\\frac{{\\Delta\\Phi}}{{\\Delta t}}\\right| = {n_turns}\\times {dphi} = {emf}\\text{{ V}}$（切勿漏乘匝数 $N$）。"
    return kc_spec(
        stem_zh=f"某 ${n_turns}$ 匝同向绕制的闭合线圈中，每匝磁通量都在均匀增加，变化率均为 $\\frac{{\\Delta\\Phi}}{{\\Delta t}} = {dphi}\\text{{ Wb/s}}$，线圈产生的感应电动势大小为：",
        stem_en=f"A ${n_turns}$-turn coil wound in one sense has a constant rate of flux change per turn of ${dphi}\\text{{ Wb/s}}$. Induced emf magnitude:",
        correct_zh=f"${emf}\\text{{ V}}$",
        correct_en=f"${emf}\\text{{ V}}$",
        distractors_zh=[
            f"${dphi}\\text{{ V}}$",
            f"${n_turns + dphi}\\text{{ V}}$",
            f"${emf // 2}\\text{{ V}}$",
        ],
        distractors_en=[
            f"${dphi}\\text{{ V}}$",
            f"${n_turns + dphi}\\text{{ V}}$",
            f"${emf // 2}\\text{{ V}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"Faraday's law gives $E = N|\\Delta\\Phi/\\Delta t| = {n_turns}\\times {dphi} = {emf}\\text{{ V}}$.",
        misc_codes=("hp_faraday_turns_n_drop", "formula_misapplied", "domain_boundary_omitted"),
        steps_zh=(
            "第1步，辨认题给的变化率属于一匝还是整组。",
            "第2步，计算各匝磁通变化率的代数和。",
            "第3步，根据法拉第定律求电动势大小，核对单位。" + solution_zh,
        ),
    )


def _hp_m8_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        solution_zh = (
            r"感应场向下以阻碍原磁通量减小，俯视电流顺时针。磁铁受到向下的吸引力，阻碍它远离。"
        )
        return kc_spec(
            stem_zh=r"条形磁铁的 N 极朝下，位于水平闭合铜环正上方，沿环轴线向上远离，向下的磁通量大小减小。忽略自感。从上方俯视，感应电流方向和铜环对磁铁的力如何？",
            correct_zh=r"顺时针，力向下",
            distractors_zh=[r"逆时针，力向下", r"顺时针，力向上", r"逆时针，力向上"],
            explanation_zh=solution_zh,
            stem_en=r"A magnet with its north pole down is above a closed horizontal copper ring. As it recedes upward along the axis, the downward flux magnitude falls. Neglect self-inductance. Viewed from above, what are the induced current direction and the direction of the force exerted by the ring on the magnet?",
            correct_en=r"Clockwise, force downward",
            distractors_en=[
                r"Counterclockwise, force downward",
                r"Clockwise, force upward",
                r"Counterclockwise, force upward",
            ],
            explanation_en=r"The induced field points down to oppose the weakening downward flux. This requires clockwise current from above. The magnet is attracted downward.",
            misc_codes=(
                "hp_lenz_induce_b_dir_err",
                "hp_ampere_lhr_angle_err",
                "hp_vector_sign_unassigned",
            ),
            steps_zh=(
                "第1步，区分离开时的原磁场方向和磁通量变化方向。",
                "第2步，用环心的感应磁场方向和观察位置判定电流方向。",
                "第3步，检查铜环对磁铁的力和磁铁运动方向的关系。" + solution_zh,
            ),
        )
    solution_zh = "楞次定律核心为“增反减同、来拒去留”：向下原磁通量增加，故感应磁场向上抵抗，对N极产生向上斥力。"
    return kc_spec(
        stem_zh="一条形磁铁 N 极朝下，从正上方沿轴线竖直靠近水平闭合铜环，向下磁通量大小增加，忽略自感，关于感应电流在环心产生的磁场方向及铜环对磁铁的力，由楞次定律判断正确的是：",
        stem_en="A bar magnet's north pole approaches a horizontal closed copper ring axially from above. Downward flux grows. Neglect self-inductance. By Lenz's law, what are the induced field at the centre and the force of the ring on the magnet?",
        correct_zh="感应磁场方向竖直向上，磁铁受到向上的排斥阻力",
        correct_en="Induced field points upward and repels the magnet upward",
        distractors_zh=[
            "感应磁场方向竖直向下，对磁铁施加向下的吸引力",
            "感应磁场方向竖直向上，但铜环对磁铁产生向下的吸引力",
            "因磁铁未接触铜环，环内不产生感应电流",
        ],
        distractors_en=[
            "Induced field points downward, pulling the magnet downward",
            "Induced field points upward but attracts the magnet downward",
            "No current is induced without physical contact",
        ],
        explanation_zh=solution_zh,
        explanation_en="Lenz's law opposes the increasing downward flux with an upward induced field, repelling the approaching N pole.",
        misc_codes=(
            "hp_lenz_induce_b_dir_err",
            "hp_ampere_lhr_angle_err",
            "hp_faraday_turns_n_drop",
        ),
        steps_zh=(
            "第1步，把铜环与条形磁铁分开，标出原磁场方向。",
            "第2步，根据原磁通量的变化判断环心感应磁场。",
            "第3步，判断靠近磁铁一面的等效磁极，核对铜环对磁铁的力。" + solution_zh,
        ),
    )


def _hp_m9_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    amp = rng.choice([4, 6])
    t_s = rng.choice([2, 4])
    if unseen:
        solution_zh = rf"振幅是两端间距的一半。由端点到平衡位置用四分之一周期，故周期为 {t_s} s，频率为 {1 / t_s:g} Hz。"
        return kc_spec(
            stem_zh=rf"水平弹簧振子在两端之间做简谐运动，两端相距 {2 * amp} cm。从左端运动到首次经过平衡位置用时 {t_s / 4:g} s。它的振幅和频率分别是多少？",
            correct_zh=rf"{amp} cm，{1 / t_s:g} Hz",
            distractors_zh=[
                rf"{2 * amp} cm，{1 / t_s:g} Hz",
                rf"{amp} cm，{4 / t_s:g} Hz",
                rf"{amp} cm，{2 / t_s:g} Hz",
            ],
            explanation_zh=solution_zh,
            stem_en=rf"A horizontal oscillator moves harmonically between turning points {2 * amp} cm apart. From the left end it first reaches equilibrium in {t_s / 4:g} s. Find its amplitude and frequency.",
            correct_en=rf"{amp} cm, {1 / t_s:g} Hz",
            distractors_en=[
                rf"{2 * amp} cm, {1 / t_s:g} Hz",
                rf"{amp} cm, {4 / t_s:g} Hz",
                rf"{amp} cm, {2 / t_s:g} Hz",
            ],
            explanation_en=rf"The amplitude is half the end-to-end distance. Reaching equilibrium takes a quarter cycle, so the period is {t_s} s and the frequency is {1 / t_s:g} Hz.",
            misc_codes=(
                "hp_disp_vs_dist_scalar_err",
                "hp_shm_phase_quarter_t_err",
                "formula_misapplied",
            ),
            steps_zh=(
                "第1步，在水平直线上标出平衡位置和两端点。",
                "第2步，比较端点间距与振幅，再画出第一次经过平衡位置的过程。",
                "第3步，求完整一次振动所需的时间，核对频率单位。" + solution_zh,
            ),
        )
    solution_zh = f"对比标准式 $x = A\\sin(\\omega t)$，振幅 $A = {amp}\\text{{ cm}}$，角频率 $\\omega = \\frac{{2\\pi}}{{{t_s}}} \\implies T = \\frac{{2\\pi}}{{\\omega}} = {t_s}\\text{{ s}}$。"
    return kc_spec(
        stem_zh=f"某简谐振动的位移方程为 $x = {amp}\\sin\\left(\\frac{{2\\pi}}{{{t_s}}}t\\right)\\text{{ cm}}$，其中 $t$ 以秒计。该振动的振幅 $A$ 与周期 $T$ 分别是：",
        stem_en=f"A simple harmonic oscillator follows $x = {amp}\\sin\\left(\\frac{{2\\pi}}{{{t_s}}}t\\right)\\text{{ cm}}$, with time in seconds. Find amplitude $A$ and period $T$:",
        correct_zh=f"$A = {amp}\\text{{ cm}},\\; T = {t_s}\\text{{ s}}$",
        correct_en=f"$A = {amp}\\text{{ cm}},\\; T = {t_s}\\text{{ s}}$",
        distractors_zh=[
            f"$A = {2 * amp}\\text{{ cm}},\\; T = {t_s}\\text{{ s}}$",
            f"$A = {amp}\\text{{ cm}},\\; T = \\frac{{2\\pi}}{{{t_s}}}\\text{{ s}}$",
            f"$A = {amp}\\text{{ cm}},\\; T = {2 * t_s}\\text{{ s}}$",
        ],
        distractors_en=[
            f"$A = {2 * amp}\\text{{ cm}},\\; T = {t_s}\\text{{ s}}$",
            f"$A = {amp}\\text{{ cm}},\\; T = \\frac{{2\\pi}}{{{t_s}}}\\text{{ s}}$",
            f"$A = {amp}\\text{{ cm}},\\; T = {2 * t_s}\\text{{ s}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"Matching $A\\sin(\\omega t)$ gives $A={amp}\\text{{ cm}}$ and $T = 2\\pi/\\omega = {t_s}\\text{{ s}}$.",
        misc_codes=(
            "hp_disp_vs_dist_scalar_err",
            "hp_dim_homogeneity_exp_err",
            "hp_shm_phase_quarter_t_err",
        ),
        steps_zh=(
            "第1步，从正弦函数的取值范围判断最大偏离量。",
            "第2步，辨别时间变量前系数的物理意义。",
            "第3步，考察相位增加一整周需要的时间，再核对周期的单位。" + solution_zh,
        ),
    )


def _hp_m9_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    use_sqrt2 = rng.choice([True, False])
    if use_sqrt2:
        n_tex, c_deg, w1, w2 = ("\\sqrt{2}", "45^\\circ", "30^\\circ", "60^\\circ")
    else:
        n_tex, c_deg, w1, w2 = ("2", "30^\\circ", "60^\\circ", "45^\\circ")
    if unseen:
        critical = 45 if use_sqrt2 else 30
        offset = rng.choice([-5, 0, 5])
        incident = critical + offset
        angle = 90 - incident
        # At 45° the complementary angle cannot serve as a different choice.
        other_angle = angle if angle != incident else 90
        state = [
            ("折射光进入空气，折射角小于 90°", "transmission into air at less than 90°"),
            ("恰达临界角，折射角为 90°", "critical incidence, refraction angle 90°"),
            ("超过临界角，发生全反射", "above the critical angle, total internal reflection"),
        ]
        index = 1 + offset // 5

        def describe(i: int, k: int) -> tuple[str, str]:
            zh, en = state[k]
            return f"入射角 {i}°，{zh}", f"Incidence {i}°, {en}"

        zh, en = describe(incident, index)
        wrong = [
            describe(other_angle, index),
            describe(incident, (index + 1) % 3),
            describe(incident, (index + 2) % 3),
        ]
        solution_zh = rf"入射角相对法线，为 {incident}°。由 $\sin C=1/n$ 得临界角为 ${c_deg}$。比较可知，{state[index][0]}。"
        return kc_spec(
            stem_zh=rf"光在折射率为 ${n_tex}$ 的透明介质中射向空气，空气折射率取 1，入射光线与界面成 {angle}° 角。哪一项判断正确？",
            correct_zh=zh,
            distractors_zh=[x for x, _ in wrong],
            explanation_zh=solution_zh,
            stem_en=rf"Light goes from a transparent medium of index ${n_tex}$ toward air of index 1. The ray makes {angle}° with the interface. Which statement is correct?",
            correct_en=en,
            distractors_en=[x for _, x in wrong],
            explanation_en=rf"Measured from the normal the angle of incidence is {incident}°. From $\sin C=1/n$ the critical angle is ${c_deg}$. This gives {state[index][1]}.",
            misc_codes=(
                "hp_refract_angle_interface_mix",
                "hp_tir_dense_to_rare_invert",
                "hp_optics_medium_ray_geom_err",
            ),
            steps_zh=(
                "第1步，画出界面和法线，标明题给角。",
                "第2步，从两介质折射率之比求出临界角。",
                "第3步，用入射角与临界角的大小关系判断光路，留意临界状态。" + solution_zh,
            ),
        )
    solution_zh = f"光从光密射向光疏，临界角满足 $\\sin C = \\frac{{1}}{{n}} = \\frac{{1}}{{{n_tex}}}$，解得 $C = {c_deg}$。"
    return kc_spec(
        stem_zh=f"光从折射率 $n = {n_tex}$ 的玻璃介质射向空气界面时（空气的折射率取 1），发生全反射的临界角 $C$ 为：",
        stem_en=f"Light travels from glass ($n={n_tex}$) toward air of index 1. What is the critical angle $C$ for total internal reflection?",
        correct_zh=f"${c_deg}$",
        correct_en=f"${c_deg}$",
        distractors_zh=[f"${w1}$", f"${w2}$", "$90^\\circ$"],
        distractors_en=[f"${w1}$", f"${w2}$", "$90^\\circ$"],
        explanation_zh=solution_zh,
        explanation_en=f"Critical angle satisfies $\\sin C = 1/n = 1/{n_tex}$, giving $C = {c_deg}$.",
        misc_codes=(
            "hp_tir_dense_to_rare_invert",
            "hp_refract_angle_interface_mix",
            "hp_optics_medium_ray_geom_err",
        ),
        steps_zh=(
            "第1步，按光的传播方向确定两侧介质的折射率。",
            "第2步，写出相对法线测角的折射定律。",
            "第3步，从折射光线趋近于界面时的方向求出临界角。" + solution_zh,
        ),
    )


def _hp_m9_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    q_in = rng.choice([300, 400, 500])
    if unseen:
        work_on = q_in
        released = rng.choice([100, 120, 180, work_on, work_on + 60])
        delta = work_on - released

        def state(value: int) -> tuple[str, str]:
            if value == 0:
                return "0 J，温度不变", "0 J, unchanged temperature"
            zh, en = ("升温", "warms") if value > 0 else ("降温", "cools")
            return f"{value:+d} J，{zh}", f"{value:+d} J, {en}"

        wrong = [state(v) for v in (work_on + released, -delta if delta else work_on, -released)]
        zh, en = state(delta)
        solution_zh = rf"按外界对气体做功为正，$\Delta U={work_on}-{released}={delta}\,\mathrm{{J}}$。一定量理想气体的内能随温度升高而增加，故内能变化与温度趋势为 {zh}。"
        return kc_spec(
            stem_zh=rf"一定量的理想气体被压缩，外界对它做功 {work_on} J，气体同时向外放热 {released} J。内能变化量和温度变化趋势是什么？",
            correct_zh=zh,
            distractors_zh=[x for x, _ in wrong],
            explanation_zh=solution_zh,
            stem_en=rf"A fixed amount of ideal gas is compressed. The surroundings do {work_on} J of work on it and it releases {released} J of heat. What are the internal energy change and temperature trend?",
            correct_en=en,
            distractors_en=[x for _, x in wrong],
            explanation_en=rf"Count work on the gas as positive. Then $\Delta U={work_on}-{released}={delta}\,\mathrm{{J}}$. For a fixed amount of ideal gas internal energy increases with temperature. The result is {en}.",
            misc_codes=("hp_thermo_first_law_sign", "sign_inversion", "formula_misapplied"),
            steps_zh=(
                "第1步，把压缩的功和放出的热量画成能量流向图。",
                "第2步，从外界对气体做功和气体吸热的代数值求内能变化。",
                "第3步，根据一定量理想气体内能与温度的关系核对结果。" + solution_zh,
            ),
        )
    w_out = rng.choice([100, 120, 180])
    du = q_in - w_out
    solution_zh = f"热力学第一定律 $\\Delta U = Q + W$，吸热 $Q=+{q_in}\\text{{ J}}$、外界对气体做功 $W=-{w_out}\\text{{ J}}$，故 $\\Delta U = +{du}\\text{{ J}}$。"
    return kc_spec(
        stem_zh=f"一定质量的理想气体从外界吸收热量 ${q_in}\\text{{ J}}$，同时对外膨胀做功 ${w_out}\\text{{ J}}$，则该气体内能的变化量 $\\Delta U$ 为：",
        stem_en=f"An ideal gas absorbs ${q_in}\\text{{ J}}$ of heat while doing ${w_out}\\text{{ J}}$ of work on its surroundings. Change in internal energy $\\Delta U$:",
        correct_zh=f"增加 ${du}\\text{{ J}}$",
        correct_en=f"$+{du}\\text{{ J}}$",
        distractors_zh=[
            f"增加 ${q_in + w_out}\\text{{ J}}$",
            f"减少 ${du}\\text{{ J}}$",
            f"增加 ${w_out}\\text{{ J}}$",
        ],
        distractors_en=[
            f"$+{q_in + w_out}\\text{{ J}}$",
            f"$-{du}\\text{{ J}}$",
            f"$+{w_out}\\text{{ J}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"With work on the gas positive, the first law gives $\\Delta U = Q + W = +{q_in} - {w_out} = +{du}\\text{{ J}}$.",
        misc_codes=("hp_thermo_first_law_sign", "sign_inversion", "formula_misapplied"),
        steps_zh=(
            "第1步，以气体为系统，确定吸热时热量的符号。",
            "第2步，区分气体对外做功和外界对气体做功。",
            "第3步，按同一个约定合并两项，再检验结果符号与能量流向是否相符。" + solution_zh,
        ),
    )


def _hp_m9_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    w0 = rng.choice([2.0, 2.5, 3.0])
    hf = w0 + rng.choice([1.2, 1.8, 2.4])
    ek = round(hf - w0, 1)
    if unseen:
        excess = rng.choice([-0.2, 0.0, 0.2, 0.5])
        new_energy = w0 + excess
        outcomes = [
            ("低于阈值，无光电子逸出", "Below threshold, no photoemission"),
            ("恰达阈值，最大初动能为 0", "At threshold, zero maximum kinetic energy"),
            (
                f"超过阈值，最大初动能 {abs(excess) or 0.2:.1f} eV",
                f"Above threshold, maximum kinetic energy {abs(excess) or 0.2:.1f} eV",
            ),
        ]
        index = 0 if excess < 0 else 1 if excess == 0 else 2
        zh, en = outcomes.pop(index)
        wrong = [
            outcomes[0],
            (f"最大初动能仍为 {ek:.1f} eV", f"Maximum kinetic energy stays at {ek:.1f} eV"),
            ("最大初动能随光强增大", "Maximum kinetic energy rises with intensity"),
        ]
        if excess <= 0:
            wrong[0] = outcomes[-1]
        solution_zh = rf"由第一次测量得逸出功为 {w0:.1f} eV。新光子的能量与逸出功之差为 {excess:g} eV。增大光强不能改变单个光子的能量，故{zh}。"
        return kc_spec(
            stem_zh=rf"测得某金属在光子能量为 {hf:.1f} eV 时遏止电压大小为 {ek:.1f} V。改用光子能量 {new_energy:.1f} eV 的单色光并增大光强，按单光子光电效应模型会怎样？",
            correct_zh=zh,
            distractors_zh=[x for x, _ in wrong],
            explanation_zh=solution_zh,
            stem_en=rf"A metal has a stopping voltage magnitude of {ek:.1f} V at a photon energy of {hf:.1f} eV. Change to {new_energy:.1f} eV photons and increase the intensity. What does the single-photon photoelectric model predict?",
            correct_en=en,
            distractors_en=[x for _, x in wrong],
            explanation_en=rf"The first measurement gives a work function of {w0:.1f} eV. The new energy per photon minus this work function is {excess:g} eV, independent of intensity. {en}.",
            misc_codes=(
                "domain_boundary_omitted",
                "hp_photoelectric_uc_nu_intercept",
                "hp_photoelectric_hnu_err",
            ),
            steps_zh=(
                "第1步，利用第一次测得的遏止电压推算最大初动能。",
                "第2步，由第一次光子的能量反求金属逸出功。",
                "第3步，比较第二次光子能量和逸出功，并判断光强在这一模型中的作用。" + solution_zh,
            ),
        )
    solution_zh = f"由爱因斯坦光电效应方程 $E_{{km}} = h\\nu - W_0 = {hf:g} - {w0:g} = {ek:g}\\text{{ eV}}$，又 $e U_c = E_{{km}}$ 得 $U_c = {ek:g}\\text{{ V}}$。"
    return kc_spec(
        stem_zh=f"某金属逸出功为 $W_0 = {w0:g}\\text{{ eV}}$，用光子能量 $h\\nu = {hf:g}\\text{{ eV}}$ 的单色光照射该金属，光电子的最大初动能与遏止电压大小分别是：",
        stem_en=f"A metal has work function $W_0={w0:g}\\text{{ eV}}$ and is illuminated by ${hf:g}\\text{{ eV}}$ photons. Maximum initial kinetic energy and stopping voltage magnitude:",
        correct_zh=f"${ek:g}\\text{{ eV}}$，${ek:g}\\text{{ V}}$",
        correct_en=f"${ek:g}\\text{{ eV}}$, ${ek:g}\\text{{ V}}$",
        distractors_zh=[
            f"${round(hf + w0, 1):g}\\text{{ eV}}$，${round(hf + w0, 1):g}\\text{{ V}}$",
            f"${hf:g}\\text{{ eV}}$，${hf:g}\\text{{ V}}$",
            f"${w0:g}\\text{{ eV}}$，${w0:g}\\text{{ V}}$",
        ],
        distractors_en=[
            f"${round(hf + w0, 1):g}\\text{{ eV}}$, ${round(hf + w0, 1):g}\\text{{ V}}$",
            f"${hf:g}\\text{{ eV}}$, ${hf:g}\\text{{ V}}$",
            f"${w0:g}\\text{{ eV}}$, ${w0:g}\\text{{ V}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"$E_{{km}} = h\\nu - W_0 = {ek:g}\\text{{ eV}}$, so stopping voltage $U_c = {ek:g}\\text{{ V}}$.",
        misc_codes=(
            "formula_misapplied",
            "hp_photoelectric_hnu_err",
            "hp_photoelectric_uc_nu_intercept",
        ),
        steps_zh=(
            "第1步，在同一能量单位下比较光子能量与逸出功。",
            "第2步，为一次光子吸收列能量方程。",
            "第3步，从遏止电压与最大初动能的关系求电压大小，核对两个单位。" + solution_zh,
        ),
    )


def _hp_m9_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    a_mass = rng.choice([238, 232, 226])
    z_num = 92 if a_mass == 238 else 90 if a_mass == 232 else 88
    if unseen:
        alpha = rng.choice([2, 3])
        beta = rng.choice([1, 2, 3])
        a_end = a_mass - 4 * alpha
        z_end = z_num - 2 * alpha + beta

        def counts(a: int, b: int) -> str:
            return rf"${a}\alpha,\ {b}\beta^-$"

        wrong = [counts(alpha, 0), counts(alpha - 1, beta), counts(alpha, 4 * alpha - beta)]
        solution_zh = rf"质量数减少 {4 * alpha}，须有 {alpha} 次 $\alpha$ 衰变，电荷数因此减少 {2 * alpha}。末核电荷数只少 {z_num - z_end}，故还需 {beta} 次 $\beta^-$ 衰变，每次使电荷数增加 1。"
        return kc_spec(
            stem_zh=rf"在只考虑 $\alpha$ 和 $\beta^-$ 衰变的核素收支模型中，母核质量数 {a_mass}、电荷数 {z_num}，末核质量数 {a_end}、电荷数 {z_end}。两种衰变各发生几次？只核算两项收支，不判断实际衰变路径。",
            correct_zh=counts(alpha, beta),
            distractors_zh=wrong,
            explanation_zh=solution_zh,
            stem_en=rf"Considering only mass and charge number balance under $\alpha$ and $\beta^-$ decay, a nucleus changes from mass number {a_mass} and atomic number {z_num} to {a_end} and {z_end} respectively. How many of each decay occur? Ignore whether this path occurs in nature.",
            correct_en=counts(alpha, beta),
            distractors_en=list(wrong),
            explanation_en=rf"The mass number drops by {4 * alpha}, requiring {alpha} alpha decays. They lower the atomic number by {2 * alpha}, followed in this accounting by an increase of {beta} due to beta-minus decay.",
            misc_codes=(
                "hp_nuclear_az_conserv_err",
                "hp_nuclear_ray_particle_err",
                "sign_inversion",
            ),
            steps_zh=(
                "第1步，比较母核与末核的质量数和电荷数。",
                "第2步，先从质量数确定哪种衰变发生了几次。",
                "第3步，代入电荷数关系求另一种衰变的次数，再核对母核与末核。" + solution_zh,
            ),
        )
    solution_zh = f"$1$ 次 $\\alpha$ 衰变放出 $^4_2\\text{{He}}$（$A$ 减 $4$、$Z$ 减 $2$），$1$ 次 $\\beta^-$ 衰变放出 $^0_{{-1}}e$（$A$ 不变、$Z$ 加 $1$），合计 $A={a_mass - 4}, Z={z_num - 1}$。"
    return kc_spec(
        stem_zh=f"只考虑质量数和电荷数的收支。原子核 $^{{{a_mass}}}_{{{z_num}}}\\text{{X}}$ 若经过 $1$ 次 $\\alpha$ 衰变与 $1$ 次 $\\beta^-$ 衰变后，生成的新核质量数与电荷数分别是：",
        stem_en=f"For a charge and mass number balance, suppose nucleus $^{{{a_mass}}}_{{{z_num}}}\\text{{X}}$ undergoes one $\\alpha$ decay and one $\\beta^-$ decay. Final mass number $A$ and atomic number $Z$:",
        correct_zh=f"$A = {a_mass - 4},\\; Z = {z_num - 1}$",
        correct_en=f"$A = {a_mass - 4},\\; Z = {z_num - 1}$",
        distractors_zh=[
            f"$A = {a_mass - 4},\\; Z = {z_num - 2}$",
            f"$A = {a_mass - 4},\\; Z = {z_num - 3}$",
            f"$A = {a_mass - 2},\\; Z = {z_num - 1}$",
        ],
        distractors_en=[
            f"$A = {a_mass - 4},\\; Z = {z_num - 2}$",
            f"$A = {a_mass - 4},\\; Z = {z_num - 3}$",
            f"$A = {a_mass - 2},\\; Z = {z_num - 1}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"One $\\alpha$ removes $(4, 2)$ and one $\\beta^-$ changes the nuclear numbers by $(0, +1)$, leaving $A={a_mass - 4}$ and $Z={z_num - 1}$.",
        misc_codes=("hp_nuclear_az_conserv_err", "sign_inversion", "hp_nuclear_ray_particle_err"),
        steps_zh=(
            "第1步，列出两种衰变中放出粒子的质量数和电荷数。",
            "第2步，按质量数、电荷数守恒分别计算子核的变化。",
            "第3步，把子核和放出的粒子一起计入，核对两项收支。" + solution_zh,
        ),
    )


def _hp_m7_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    q_micro = rng.choice([2, 3, 4])
    u_ab = rng.choice([10, 15, 20])
    w_ab = -q_micro * u_ab
    if unseen:
        solution_zh = rf"动能增加，电势能减少 {-w_ab} μJ。利用 $\Delta E_p=q(\varphi_Q-\varphi_P)$，除以负电荷量得 +{u_ab} V。"
        return kc_spec(
            stem_zh=rf"一个电荷量为 −{q_micro} μC 的粒子从 P 到 Q，只有静电力做功，动能增加 {-w_ab} μJ。求 $\varphi_Q-\varphi_P$。",
            correct_zh=rf"+{u_ab} V",
            distractors_zh=[rf"−{u_ab} V", rf"+{q_micro * u_ab} V", r"0 V"],
            explanation_zh=solution_zh,
            stem_en=rf"A particle with charge −{q_micro} μC gains {-w_ab} μJ of kinetic energy from P to Q. Only the electrostatic force does work. Find $\varphi_Q-\varphi_P$.",
            correct_en=rf"+{u_ab} V",
            distractors_en=[rf"−{u_ab} V", rf"+{q_micro * u_ab} V", r"0 V"],
            explanation_en=rf"The potential energy change is {w_ab} μJ. Divide by the negative charge using $\Delta E_p=q(\varphi_Q-\varphi_P)$ to obtain +{u_ab} V.",
            misc_codes=(
                "hp_ep_neg_charge_phi_err",
                "formula_misapplied",
                "hp_equipotential_perp_miss",
            ),
            steps_zh=(
                "第1步，确定只有哪一个力做功，写出动能变化。",
                "第2步，从能量关系求出电势能的变化。",
                "第3步，带着电荷的正负号求末电势减初电势，按电场力做功回代。" + solution_zh,
            ),
        )
    solution_zh = rf"沿电场线方向电势必降低；由 $W_{{AB}} = q U_{{AB}} = (-{q_micro}\times 10^{{-6}})({u_ab}) = {w_ab}\times 10^{{-6}}\text{{ J}} < 0$，电场力做负功导致电势能 $E_p = q\varphi$ 增加。"
    return kc_spec(
        stem_zh=rf"在静电场中，把负电荷 $q = -{q_micro}\times 10^{{-6}}\text{{ C}}$ 沿电场线方向从 $A$ 点移到 $B$ 点，已知两点的电势差大小为 ${u_ab}\text{{ V}}$。电势如何变化，电场力做功多少，电势能 $E_p$ 如何变化：",
        stem_en=rf"A negative charge $q = -{q_micro}\times 10^{{-6}}\text{{ C}}$ moves along the electric field from $A$ to $B$. The magnitude of the potential difference is ${u_ab}\text{{ V}}$. How does potential change, what work does the field do and how does $E_p$ change?",
        correct_zh=rf"电势降低，电场力做功 ${w_ab}\times 10^{{-6}}\text{{ J}}$，电势能增加",
        correct_en=rf"Potential decreases, the field does ${w_ab}\times 10^{{-6}}\text{{ J}}$ work so $E_p$ increases",
        distractors_zh=[
            rf"电势降低，电场力做功 $+{-w_ab}\times 10^{{-6}}\text{{ J}}$，电势能减少",
            rf"电势升高，电场力做功 $+{-w_ab}\times 10^{{-6}}\text{{ J}}$，电势能减少",
            r"电势不变，电场力做功为零，电势能也不变",
        ],
        distractors_en=[
            rf"Potential decreases, the field does $+{-w_ab}\times 10^{{-6}}\text{{ J}}$ work and $E_p$ decreases",
            rf"Potential increases, the field does $+{-w_ab}\times 10^{{-6}}\text{{ J}}$ work and $E_p$ decreases",
            r"Potential is unchanged, the field does zero work and $E_p$ is unchanged",
        ],
        misc_codes=(
            "hp_ep_neg_charge_phi_err",
            "hp_efield_u_ed_proj_err",
            "hp_equipotential_perp_miss",
        ),
        explanation_zh=solution_zh,
        explanation_en=rf"Potential drops along $\vec{{E}}$; $W_{{AB}} = q U_{{AB}} = {w_ab}\times 10^{{-6}}\text{{ J}} < 0$, so $E_p$ increases.",
        steps_zh=(
            r"第1步，从电场线的指向比较两点电势，判定 $U_{AB}$ 的符号。",
            r"第2步，写出电场力做功的表达式，代入时保留电荷的符号。",
            r"第3步，用电势能的变化核对电场力所做的功。" + solution_zh,
        ),
    )


TEMPLATES: dict[str, KcSpecFn] = {
    "h_phys.m1.k1": _hp_m1_k1,
    "h_phys.m1.k3": _hp_m1_k3,
    "h_phys.m1.k4": _hp_m1_k4,
    "h_phys.m1.k5": _hp_m1_k5,
    "h_phys.m1.k6": _hp_m1_k6,
    "h_phys.m2.k1": _hp_m2_k1,
    "h_phys.m2.k2": _hp_m2_k2,
    "h_phys.m2.k4": _hp_m2_k4,
    "h_phys.m2.k5": _hp_m2_k5,
    "h_phys.m2.k6": _hp_m2_k6,
    "h_phys.m3.k1": _hp_m3_k1,
    "h_phys.m3.k2": _hp_m3_k2,
    "h_phys.m3.k3": _hp_m3_k3,
    "h_phys.m3.k4": _hp_m3_k4,
    "h_phys.m3.k5": _hp_m3_k5,
    "h_phys.m4.k1": _hp_m4_k1,
    "h_phys.m4.k2": _hp_m4_k2,
    "h_phys.m4.k4": _hp_m4_k4,
    "h_phys.m4.k5": _hp_m4_k5,
    "h_phys.m4.k6": _hp_m4_k6,
    "h_phys.m5.k1": _hp_m5_k1,
    "h_phys.m5.k2": _hp_m5_k2,
    "h_phys.m5.k3": _hp_m5_k3,
    "h_phys.m5.k4": _hp_m5_k4,
    "h_phys.m5.k5": _hp_m5_k5,
    "h_phys.m6.k1": _hp_m6_k1,
    "h_phys.m6.k2": _hp_m6_k2,
    "h_phys.m6.k4": _hp_m6_k4,
    "h_phys.m6.k5": _hp_m6_k5,
    "h_phys.m6.k6": _hp_m6_k6,
    "h_phys.m7.k1": _hp_m7_k1,
    "h_phys.m7.k2": _hp_m7_k2,
    "h_phys.m7.k3": _hp_m7_k3,
    "h_phys.m7.k4": _hp_m7_k4,
    "h_phys.m7.k5": _hp_m7_k5,
    "h_phys.m7.k6": _hp_m7_k6,
    "h_phys.m8.k1": _hp_m8_k1,
    "h_phys.m8.k2": _hp_m8_k2,
    "h_phys.m8.k3": _hp_m8_k3,
    "h_phys.m8.k5": _hp_m8_k5,
    "h_phys.m8.k6": _hp_m8_k6,
    "h_phys.m9.k1": _hp_m9_k1,
    "h_phys.m9.k3": _hp_m9_k3,
    "h_phys.m9.k4": _hp_m9_k4,
    "h_phys.m9.k5": _hp_m9_k5,
    "h_phys.m9.k6": _hp_m9_k6,
}


# ---------------------------------------------------------------------------
# Hybrid-V2 High-School Physics Union Sub-KCs (47 distinct generators)
# ---------------------------------------------------------------------------


def _hp_u01_t01_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        d1 = rng.choice([12, 16, 20])
        d2 = rng.choice([4, 6])
        disp = d1 - d2
        dist = d1 + d2
        return kc_spec(
            stem_zh=rf"以向东为正方向建立一维坐标轴，某质点先向东移动 ${d1}\text{{ m}}$，随后反向向西移动 ${d2}\text{{ m}}$，则该质点全过程的路程与位移分别为：",
            stem_en=rf"Taking east as positive, a particle moves ${d1}\text{{ m}}$ east then ${d2}\text{{ m}}$ west. Distance and displacement:",
            correct_zh=rf"路程 ${dist}\text{{ m}}$，位移 $+{disp}\text{{ m}}$",
            correct_en=rf"Distance ${dist}\text{{ m}}$, displacement $+{disp}\text{{ m}}$",
            distractors_zh=[
                rf"路程 ${disp}\text{{ m}}$，位移 $+{dist}\text{{ m}}$",
                rf"路程 ${dist}\text{{ m}}$，位移 $-{disp}\text{{ m}}$",
                rf"路程 $+{disp}\text{{ m}}$，位移 $+{disp}\text{{ m}}$",
            ],
            distractors_en=[
                rf"Distance ${disp}\text{{ m}}$, displacement $+{dist}\text{{ m}}$",
                rf"Distance ${dist}\text{{ m}}$, displacement $-{disp}\text{{ m}}$",
                rf"Distance $+{disp}\text{{ m}}$, displacement $+{disp}\text{{ m}}$",
            ],
            misc_codes=(
                "hp_disp_vs_dist_scalar_err",
                "hp_vector_sign_unassigned",
                "domain_boundary_omitted",
            ),
            explanation_zh=rf"路程为标量轨迹总长 ${d1}+{d2}={dist}\text{{ m}}$；位移需先声明正方向，反向物理量取负号赋值，故 $\Delta x = +{d1} + (-{d2}) = +{disp}\text{{ m}}$。",
            explanation_en=rf"Distance is scalar sum ${dist}\text{{ m}}$; signed displacement is $+{d1} - {d2} = +{disp}\text{{ m}}$.",
            steps_zh=(
                r"第1步（一维矢量正方向声明）：设向东为正方向。",
                rf"第2步（反向物理量负号赋值）：向西位移记为 $-{d2}\text{{ m}}$。",
                rf"第3步（区分路程与位移）：路程 ${dist}\text{{ m}}$，位移 $+{disp}\text{{ m}}$。",
            ),
        )
    v0 = rng.choice([6, 8, 10])
    v1 = rng.choice([4, 6])
    t = rng.choice([2, 4])
    acc = Fraction(-v1 - v0, t)
    return kc_spec(
        stem_zh=rf"取向右为正。小车沿直轨先向右运动，速率为 ${v0}\text{{ m/s}}$，${t}\text{{ s}}$ 后小车已向左运动，速率为 ${v1}\text{{ m/s}}$。这段时间内速度变化量 $\Delta v$ 与平均加速度 $a$ 分别是多少？",
        stem_en=rf"Take right as positive. A cart moves right at ${v0}\text{{ m/s}}$ and, ${t}\text{{ s}}$ later, left at ${v1}\text{{ m/s}}$. Find $\Delta v$ and the average acceleration $a$.",
        correct_zh=rf"$\Delta v = -{v1 + v0}\text{{ m/s}}$，$a = {fmt_frac(acc)}\text{{ m/s}}^2$",
        correct_en=rf"$\Delta v = -{v1 + v0}\text{{ m/s}}$, $a = {fmt_frac(acc)}\text{{ m/s}}^2$",
        distractors_zh=[
            rf"$\Delta v = {v1 - v0}\text{{ m/s}}$，$a = {fmt_frac(Fraction(v1 - v0, t))}\text{{ m/s}}^2$",
            rf"$\Delta v = +{v1 + v0}\text{{ m/s}}$，$a = +{fmt_frac(Fraction(v1 + v0, t))}\text{{ m/s}}^2$",
            rf"$\Delta v = -{v0}\text{{ m/s}}$，$a = {fmt_frac(Fraction(-v0, t))}\text{{ m/s}}^2$",
        ],
        distractors_en=[
            rf"$\Delta v = {v1 - v0}\text{{ m/s}}$, $a = {fmt_frac(Fraction(v1 - v0, t))}\text{{ m/s}}^2$",
            rf"$\Delta v = +{v1 + v0}\text{{ m/s}}$, $a = +{fmt_frac(Fraction(v1 + v0, t))}\text{{ m/s}}^2$",
            rf"$\Delta v = -{v0}\text{{ m/s}}$, $a = {fmt_frac(Fraction(-v0, t))}\text{{ m/s}}^2$",
        ],
        misc_codes=("hp_vector_sign_unassigned", "sign_inversion", "domain_boundary_omitted"),
        explanation_zh=rf"一维矢量正方向声明后，末速度反向取负号 $v = -{v1}\text{{ m/s}}$，故 $\Delta v = v - v_0 = -{v1} - {v0} = -{v1 + v0}\text{{ m/s}}$，$a = \frac{{\Delta v}}{{t}} = {fmt_frac(acc)}\text{{ m/s}}^2$。",
        explanation_en=rf"With final velocity $v=-{v1}\text{{ m/s}}$, $\Delta v = -{v1 + v0}\text{{ m/s}}$ and $a = {fmt_frac(acc)}\text{{ m/s}}^2$.",
        steps_zh=(
            r"第1步（一维矢量正方向声明）：设初速度方向为正方向。",
            rf"第2步（反向物理量负号赋值）：末速度 $v = -{v1}\text{{ m/s}}$。",
            rf"第3步（计算矢量差）：$\Delta v = -{v1 + v0}\text{{ m/s}}$，$a = {fmt_frac(acc)}\text{{ m/s}}^2$。",
        ),
    )


def _hp_u01_t07_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    a = rng.choice([4, 6])
    if unseen:
        v0 = rng.choice([20, 24])
        t_stop = fmt_frac(Fraction(v0, a))
        x_last1 = Fraction(a, 2)
        return kc_spec(
            stem_zh=rf"取初速方向为正，汽车以初速度 $v_0 = {v0}\text{{ m/s}}$ 刹车做匀减速直线运动，加速度大小为 ${a}\text{{ m/s}}^2$，求汽车停下前最后 $1\text{{ s}}$ 内的位移：",
            stem_en=rf"Taking the initial direction as positive, a car brakes from $v_0 = {v0}\text{{ m/s}}$ with deceleration ${a}\text{{ m/s}}^2$. Displacement in its last $1\text{{ s}}$ before stopping:",
            correct_zh=rf"${fmt_frac(x_last1)}\text{{ m}}$",
            correct_en=rf"${fmt_frac(x_last1)}\text{{ m}}$",
            distractors_zh=[
                rf"${a}\text{{ m}}$",
                rf"${v0 - a // 2}\text{{ m}}$",
                rf"${fmt_frac(Fraction(v0 * v0, 2 * a))}\text{{ m}}$",
            ],
            distractors_en=[
                rf"${a}\text{{ m}}$",
                rf"${v0 - a // 2}\text{{ m}}$",
                rf"${fmt_frac(Fraction(v0 * v0, 2 * a))}\text{{ m}}$",
            ],
            misc_codes=(
                "hp_kinematics_avg_v_err",
                "hp_disp_vs_dist_scalar_err",
                "hp_xt_vt_slope_area_mix",
            ),
            explanation_zh=rf"先验总刹车时间 $t_{{\text{{停}}}} = \frac{{{v0}}}{{{a}}} = {t_stop}\text{{ s}} > 1\text{{ s}}$；由逆向思维，最后 $1\text{{ s}}$ 等效于初速度为零、加速度 ${a}\text{{ m/s}}^2$ 的前 $1\text{{ s}}$ 运动：$x = \frac{{1}}{{2}}a\cdot 1^2 = {fmt_frac(x_last1)}\text{{ m}}$。",
            explanation_en=rf"Stopping time is ${t_stop}\text{{ s}} > 1\text{{ s}}$; reversing from rest gives $\frac{{1}}{{2}}({a})(1)^2 = {fmt_frac(x_last1)}\text{{ m}}$.",
            steps_zh=(
                "先核对汽车从开始制动到停下用时是否超过一秒。",
                "在速度图上只圈出紧靠停车时刻的那一秒。由这个三角形的底和高怎样计算位移？",
                f"停车前一秒的速度由 ${a}\\text{{ m/s}}$ 降为零，位移为 $\\frac12\\times {a}\\times 1={a / 2:g}\\text{{ m}}$。不要代入刚开始刹车时的速度。",
            ),
        )
    v0 = a * rng.choice([3, 4, 5])
    t_stop = v0 // a
    t_ask = t_stop + rng.choice([2, 3])
    x_stop = v0 * v0 // (2 * a)
    x_over = v0 * t_ask - a * t_ask * t_ask // 2
    return kc_spec(
        stem_zh=rf"取初速方向为正，汽车以 $v_0 = {v0}\text{{ m/s}}$ 开始匀减速直线制动，加速度大小为 $a = {a}\text{{ m/s}}^2$（刹停即止不倒退），求从开始刹车算起 $t = {t_ask}\text{{ s}}$ 内的实际位移：",
        stem_en=rf"Taking the initial direction as positive, a car brakes from ${v0}\text{{ m/s}}$ at ${a}\text{{ m/s}}^2$ (stops at rest). Find actual displacement in ${t_ask}\text{{ s}}$:",
        correct_zh=rf"${x_stop}\text{{ m}}$",
        correct_en=rf"${x_stop}\text{{ m}}$",
        distractors_zh=[
            rf"${x_over}\text{{ m}}$",
            rf"${v0 * t_ask}\text{{ m}}$",
            rf"${2 * x_stop}\text{{ m}}$",
        ],
        distractors_en=[
            rf"${x_over}\text{{ m}}$",
            rf"${v0 * t_ask}\text{{ m}}$",
            rf"${2 * x_stop}\text{{ m}}$",
        ],
        misc_codes=(
            "hp_brake_stop_overshoot",
            "hp_kinematics_avg_v_err",
            "hp_xt_vt_slope_area_mix",
        ),
        explanation_zh=rf"先算刹车停止时间 $t_{{\text{{停}}}} = \frac{{v_0}}{{a}} = \frac{{{v0}}}{{{a}}} = {t_stop}\text{{ s}}$；因所问 ${t_ask}\text{{ s}} > {t_stop}\text{{ s}}$，必须用 $t_{{\text{{停}}}}$ 求位移：$x = \frac{{v_0^2}}{{2a}} = {x_stop}\text{{ m}}$。",
        explanation_en=rf"Stop time $t_{{\text{{stop}}}} = {t_stop}\text{{ s}} < {t_ask}\text{{ s}}$, so actual displacement is $v_0^2/(2a) = {x_stop}\text{{ m}}$.",
        steps_zh=(
            rf"第1步（先算停止时间）：$t_{{\text{{停}}}} = \frac{{{v0}}}{{{a}}} = {t_stop}\text{{ s}}$。",
            rf"第2步（越界判定）：${t_ask}\text{{ s}} > {t_stop}\text{{ s}}$，不能代 ${t_ask}\text{{ s}}$。",
            rf"第3步（代入停下时间）：$x = \frac{{{v0}^2}}{{2\times {a}}} = {x_stop}\text{{ m}}$。",
        ),
    )


def _hp_u01_t09_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        v_peak = rng.choice([4, 6, 8])
        t_tot = rng.choice([6, 8])
        disp = v_peak * t_tot // 2
        return kc_spec(
            stem_zh=rf"某质点运动的 $v$-$t$ 图线与时间轴围成等腰三角形，在 $0 \sim {t_tot}\text{{ s}}$ 内速度从零线性增大再线性减至零，最大值为 ${v_peak}\text{{ m/s}}$。关于该质点在峰顶两侧及全过程的说法正确的是：",
            stem_en=rf"A particle's $v$-$t$ graph is an isosceles triangle above the time axis over $0$ to ${t_tot}\text{{ s}}$ with peak ${v_peak}\text{{ m/s}}$. Which is true?",
            correct_zh=rf"峰顶两侧斜率异号，速度同向。全过程位移等于图像面积 ${disp}\text{{ m}}$",
            correct_en=rf"Slopes have opposite signs on either side of the peak while motion stays forward. The displacement equals area ${disp}\text{{ m}}$",
            distractors_zh=[
                r"通过峰顶后速度方向立即反向",
                rf"斜率表示速度，面积表示加速度，全过程位移为 ${v_peak}\text{{ m}}$",
                r"$v$-$t$ 图像上的倾斜直线表明质点在做曲线运动",
            ],
            distractors_en=[
                "Velocity reverses direction at peak",
                rf"Slope gives velocity and area gives acceleration; displacement ${v_peak}\text{{ m}}$",
                "Slanted line means curved trajectory",
            ],
            misc_codes=(
                "hp_accel_dir_vel_dir_mix",
                "hp_xt_vt_slope_area_mix",
                "hp_particle_model_ref_err",
            ),
            explanation_zh=rf"$v$-$t$ 图像纵坐标代表瞬时速度、斜率代表加速度、有向面积代表位移。除起点和终点外速度均正，峰顶两侧加速度方向相反，尖点本身没有唯一斜率，面积 $\frac{{1}}{{2}}\times {t_tot}\times {v_peak} = {disp}\text{{ m}}$ 即位移。",
            explanation_en=rf"In a $v$-$t$ graph, ordinate is $v$ (positive between endpoints), slope is $a$ (opposite signs on the two sides of the peak), area is displacement ${disp}\text{{ m}}$.",
            steps_zh=(
                "分别观察峰顶前后速度的符号和速度的增减。",
                "在同一时刻，纵坐标的正负和斜率的正负各说明什么？再求图线与时间轴围成的有向面积。",
                rf"$v$-$t$ 图像纵坐标代表瞬时速度、斜率代表加速度、有向面积代表位移。除起点和终点外速度均正，峰顶两侧加速度方向相反，尖点本身没有唯一斜率，面积 $\frac{{1}}{{2}}\times {t_tot}\times {v_peak} = {disp}\text{{ m}}$ 即位移。",
            ),
        )
    k = rng.choice([2, 3, 4])
    return kc_spec(
        stem_zh=rf"同一时段内，一辆车的 $x$-$t$ 图线为斜率 ${k}\text{{ m/s}}$ 的直线。对照它的 $v$-$t$ 图像，关于斜率与面积的说法哪项正确？",
        stem_en=rf"A cart has a straight $x$-$t$ graph of slope ${k}\text{{ m/s}}$. Comparing its $v$-$t$ graph over the same interval, which interpretation is correct?",
        correct_zh=r"$x$-$t$ 图像斜率是速度；$v$-$t$ 图像斜率是加速度、与时间轴间的有向面积是位移",
        correct_en=r"$x$-$t$ slope is velocity; $v$-$t$ slope is acceleration and signed area is displacement",
        distractors_zh=[
            r"$x$-$t$ 图像与时间轴围成的面积表示位移，$v$-$t$ 图像面积表示速度",
            r"$x$-$t$ 图线斜率为正，所以速度大小一定随时间增加",
            r"$x$-$t$ 与 $v$-$t$ 图像图线本身的几何形状均代表物体实际运动轨迹",
        ],
        distractors_en=[
            "$x$-$t$ area equals displacement and $v$-$t$ area equals velocity",
            "The positive slope of the $x$-$t$ graph implies increasing speed",
            "Graph shape directly shows 2D physical path",
        ],
        misc_codes=(
            "hp_xt_vt_slope_area_mix",
            "hp_accel_dir_vel_dir_mix",
            "hp_particle_model_ref_err",
        ),
        explanation_zh=rf"位置图斜率为 ${k}\text{{ m/s}}$，故速度图是一条水平线，加速度为零。速度图的有向面积给出位移，位置图的面积不能当作位移。",
        explanation_en=rf"The constant slope of the position graph gives $v={k}\text{{ m/s}}$. The velocity graph is horizontal, so acceleration is zero. Its signed area gives displacement.",
        steps_zh=(
            "写出两张图纵轴与横轴各自的单位。",
            "将纵坐标的变化量除以时间间隔，再把纵坐标乘以时间间隔。两种运算分别对应什么量？",
            rf"位置图斜率为 ${k}\text{{ m/s}}$，故速度图是一条水平线，加速度为零。速度图的有向面积给出位移，位置图的面积不能当作位移。",
        ),
    )


def _hp_u02_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    m = rng.choice([2, 4, 5])
    mu = rng.choice([Fraction(3, 10), Fraction(4, 10)])
    f_max = int(mu * m * 10)
    if unseen:
        f_pull = f_max + rng.choice([3, 5])
        return kc_spec(
            stem_zh=rf"质量 $m = {m}\text{{ kg}}$ 的木箱起初静止在水平地面上，动摩擦因数 $\mu = {float(mu):.1f}$（本模型取最大静摩擦力等于滑动摩擦力，$g = 10\text{{ m/s}}^2$）。现用水平力 $F = {f_pull}\text{{ N}}$ 拉木箱，地面对木箱的摩擦力大小是：",
            stem_en=rf"A ${m}\text{{ kg}}$ crate starts at rest on a level floor (assume equal static and kinetic coefficients $\mu={float(mu):.1f}$, $g=10\text{{ m/s}}^2$) is pulled horizontally by $F={f_pull}\text{{ N}}$. Friction force:",
            correct_zh=rf"${f_max}\text{{ N}}$",
            correct_en=rf"${f_max}\text{{ N}}$",
            distractors_zh=[
                rf"${f_pull}\text{{ N}}$",
                rf"${f_pull + f_max}\text{{ N}}$",
                rf"${m * 10}\text{{ N}}$",
            ],
            distractors_en=[
                rf"${f_pull}\text{{ N}}$",
                rf"${f_pull + f_max}\text{{ N}}$",
                rf"${m * 10}\text{{ N}}$",
            ],
            misc_codes=(
                "hp_static_vs_kinetic_fric",
                "hp_fric_dir_vs_motion_dir",
                "hp_fbd_missing_force",
            ),
            explanation_zh=rf"先算最大静摩擦界限 $f_{{\max}} = \mu mg = {float(mu):.1f}\times {m}\times 10 = {f_max}\text{{ N}}$；因外力 ${f_pull}\text{{ N}} > f_{{\max}}$，木箱相对地面滑动，摩擦力定格为滑动摩擦力 $\mu F_N = {f_max}\text{{ N}}$。",
            explanation_en=rf"Threshold $f_{{\max}} = \mu mg = {f_max}\text{{ N}} < {f_pull}\text{{ N}}$, so kinetic friction is ${f_max}\text{{ N}}$.",
            steps_zh=(
                "箱子起初静止。要判定它会不会动，需先求哪个界限？",
                "由竖直平衡求支持力。把拉力和静摩擦上限比较，再按相对运动情况选择摩擦力公式。",
                f"拉力超过静摩擦上限，箱子滑动。滑动摩擦力大小为 $f=\\mu mg={f_max}\\text{{ N}}$。",
            ),
        )
    f_push = f_max - rng.choice([2, 3])
    return kc_spec(
        stem_zh=rf"质量 $m = {m}\text{{ kg}}$ 的木箱静止在水平面上，已知最大静摩擦力 $f_{{\max}} = {f_max}\text{{ N}}$（$\mu = {float(mu):.1f}$，$g = 10\text{{ m/s}}^2$）。现用水平推力 $F = {f_push}\text{{ N}}$ 推木箱，先判界限再求解此时摩擦力大小为：",
        stem_en=rf"A ${m}\text{{ kg}}$ box at rest has $f_{{\max}}={f_max}\text{{ N}}$ on a level floor. Pushed horizontally by $F={f_push}\text{{ N}}$, find the friction force:",
        correct_zh=rf"${f_push}\text{{ N}}$",
        correct_en=rf"${f_push}\text{{ N}}$",
        distractors_zh=[
            rf"${f_max}\text{{ N}}$",
            rf"${f_max + f_push}\text{{ N}}$",
            r"$0\text{ N}$",
        ],
        distractors_en=[
            rf"${f_max}\text{{ N}}$",
            rf"${f_max + f_push}\text{{ N}}$",
            r"$0\text{ N}$",
        ],
        misc_codes=(
            "hp_static_vs_kinetic_fric",
            "hp_fric_dir_vs_motion_dir",
            "hp_fbd_missing_force",
        ),
        explanation_zh=rf"求摩擦力必须“先判动静”：因为 $F = {f_push}\text{{ N}} \le f_{{\max}} = {f_max}\text{{ N}}$，木箱仍静止，水平方向上推力与静摩擦力平衡，故 $f = F = {f_push}\text{{ N}}$。",
        explanation_en=rf"Since $F = {f_push}\text{{ N}} \le f_{{\max}}$, the box remains static and $f = F = {f_push}\text{{ N}}$.",
        steps_zh=(
            "先假设箱子仍静止，画出水平方向上外力的方向。",
            "比较维持平衡所需的摩擦力和题目给出的上限。接触面能否提供所需的摩擦力？",
            f"所需摩擦力未超过上限，箱子静止。静摩擦力与推力平衡，大小为 ${f_push}\\text{{ N}}$。",
        ),
    )


def _hp_u02_t08_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    m1 = rng.choice([2, 3])
    m2 = rng.choice([4, 5])
    if unseen:
        m_a, m_b = m1, m2
        f_horiz = rng.choice([12, 18])
        return kc_spec(
            stem_zh=rf"将质量为 $m_A = {m_a}\text{{ kg}}$、$m_B = {m_b}\text{{ kg}}$ 的两物块叠放静止在粗糙水平地面上，今用水平向右拉力 $F = {f_horiz}\text{{ N}}$ 拉下方物块 $B$ 且两物块仍保持静止。协同运用整体法与隔离法，地面对 $B$ 的摩擦力及 $B$ 对 $A$ 的摩擦力大小分别为：",
            stem_en=rf"Block $A$ (${m_a}\text{{ kg}}$) sits on $B$ (${m_b}\text{{ kg}}$) on a rough level floor. Pulling $B$ horizontally with $F={f_horiz}\text{{ N}}$ keeps both at rest. Ground friction on $B$ and friction between $A, B$:",
            correct_zh=rf"地面对 $B$ 为 ${f_horiz}\text{{ N}}$，$B$ 对 $A$ 为 $0\text{{ N}}$",
            correct_en=rf"Ground on $B$: ${f_horiz}\text{{ N}}$; $B$ on $A$: $0\text{{ N}}$",
            distractors_zh=[
                rf"地面对 $B$ 为 $0\text{{ N}}$，$B$ 对 $A$ 为 ${f_horiz}\text{{ N}}$",
                rf"地面对 $B$ 为 ${f_horiz}\text{{ N}}$，$B$ 对 $A$ 为 ${f_horiz}\text{{ N}}$",
                rf"地面对 $B$ 为 ${f_horiz // 2}\text{{ N}}$，$B$ 对 $A$ 为 ${f_horiz // 2}\text{{ N}}$",
            ],
            distractors_en=[
                rf"Ground: $0\text{{ N}}$; $B$ on $A$: ${f_horiz}\text{{ N}}$",
                rf"Ground: ${f_horiz}\text{{ N}}$; $B$ on $A$: ${f_horiz}\text{{ N}}$",
                rf"Ground: ${f_horiz // 2}\text{{ N}}$; $B$ on $A$: ${f_horiz // 2}\text{{ N}}$",
            ],
            misc_codes=("hp_fbd_missing_force", "hp_static_vs_kinetic_fric", "formula_misapplied"),
            explanation_zh=rf"从水平方向看，$A+B$ 整体受到向右的拉力 $F={f_horiz}\text{{ N}}$ 和向左的地面静摩擦力，二者平衡。地面对 $B$ 的静摩擦力大小为 ${f_horiz}\text{{ N}}$；隔离法求内力：单独隔离 $A$，水平方向若受摩擦则无法平衡，故 $f_{{BA}}=0$。",
            explanation_en=rf"Whole-system balance gives ground friction ${f_horiz}\text{{ N}}$; isolating $A$ (no other horizontal force) gives $f_{{BA}}=0$.",
            steps_zh=(
                "先圈出两物块组成的整体，哪些水平作用力来自整体以外？",
                "再单独画出上块的受力图。如果它受到水平摩擦力，还能找到另一个水平力来平衡吗？",
                rf"从水平方向看，$A+B$ 整体受到向右的拉力 $F={f_horiz}\text{{ N}}$ 和向左的地面静摩擦力，二者平衡。地面对 $B$ 的静摩擦力大小为 ${f_horiz}\text{{ N}}$；隔离法求内力：单独隔离 $A$，水平方向若受摩擦则无法平衡，故 $f_{{BA}}=0$。",
            ),
        )
    f_horiz = rng.choice([10, 14, 16])
    n_ground = (m1 + m2) * 10
    return kc_spec(
        stem_zh=rf"物块 $A$（$m_A = {m1}\text{{ kg}}$）叠放在物块 $B$（$m_B = {m2}\text{{ kg}}$）上静止于粗糙水平面（$g = 10\text{{ m/s}}^2$），水平向右拉力 $F = {f_horiz}\text{{ N}}$ 作用在上方物块 $A$ 上，整体仍静止。利用整体法与隔离法求地面对 $B$ 的支持力与静摩擦力大小分别为：",
        stem_en=rf"Block $A$ (${m1}\text{{ kg}}$) rests on $B$ (${m2}\text{{ kg}}$) on a rough floor ($g=10\text{{ m/s}}^2$). Pulling $A$ right with $F={f_horiz}\text{{ N}}$ leaves both static. Magnitudes of the ground normal force and friction on $B$:",
        correct_zh=rf"支持力 ${n_ground}\text{{ N}}$，静摩擦力 ${f_horiz}\text{{ N}}$",
        correct_en=rf"Normal ${n_ground}\text{{ N}}$, static friction ${f_horiz}\text{{ N}}$",
        distractors_zh=[
            rf"支持力 ${m2 * 10}\text{{ N}}$，静摩擦力 ${f_horiz}\text{{ N}}$",
            rf"支持力 ${n_ground}\text{{ N}}$，静摩擦力 $0\text{{ N}}$",
            rf"支持力 ${m1 * 10}\text{{ N}}$，静摩擦力 ${f_horiz}\text{{ N}}$",
        ],
        distractors_en=[
            rf"Normal ${m2 * 10}\text{{ N}}$, friction ${f_horiz}\text{{ N}}$",
            rf"Normal ${n_ground}\text{{ N}}$, friction $0\text{{ N}}$",
            rf"Normal ${m1 * 10}\text{{ N}}$, friction ${f_horiz}\text{{ N}}$",
        ],
        misc_codes=("hp_fbd_missing_force", "hp_static_vs_kinetic_fric", "hp_newton_action_pair"),
        explanation_zh=rf"求地面对 $B$ 的外力直接把 $A+B$ 看作整体：竖直方向支持力平衡总重力 $N = ({m1}+{m2})g = {n_ground}\text{{ N}}$；水平方向静摩擦力平衡拉力 $F$，得 $f = {f_horiz}\text{{ N}}$。",
        explanation_en=rf"Treating $A+B$ as one system gives $N = ({m1}+{m2})g = {n_ground}\text{{ N}}$ and ground friction $f = F = {f_horiz}\text{{ N}}$.",
        steps_zh=(
            "把两块看成整体，逐一标出来自整体以外的力。",
            "竖直与水平方向分别需要平衡哪些力？若再隔离上块，块间摩擦的方向怎样？",
            rf"求地面对 $B$ 的外力直接把 $A+B$ 看作整体：竖直方向支持力平衡总重力 $N = ({m1}+{m2})g = {n_ground}\text{{ N}}$；水平方向静摩擦力平衡拉力 $F$，得 $f = {f_horiz}\text{{ N}}$。",
        ),
    )


def _hp_u02_t08_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    m = rng.choice([2, 4, 5])
    if unseen:
        return kc_spec(
            stem_zh=rf"质量为 $m = {m}\text{{ kg}}$ 的滑块在倾角为 $\theta$ 的光滑斜面上静止且紧靠与斜面垂直的光滑挡板（重力加速度为 $g$）。斜面固定。对任意锐角 $\theta$，求滑块对斜面的压力 $N$ 与对挡板的压力 $F$ 的大小，并用 $\theta \to 0$ 检验。",
            stem_en=rf"A block ($m={m}\text{{ kg}}$) rests on a smooth $\theta$-incline against a smooth wall perpendicular to the slope. For any acute angle $\theta$, find the magnitudes of the forces on the fixed incline $N$ and stop $F$. Check the limit $\theta\to 0$.",
            correct_zh=r"$N = mg\cos\theta$，$F = mg\sin\theta$",
            correct_en=r"$N = mg\cos\theta$, $F = mg\sin\theta$",
            distractors_zh=[
                r"$N = mg\sin\theta$，$F = mg\cos\theta$",
                r"$N = \frac{mg}{\cos\theta}$，$F = mg\tan\theta$",
                r"$N = mg$，$F = mg\sin\theta$",
            ],
            distractors_en=[
                r"$N = mg\sin\theta$, $F = mg\cos\theta$",
                r"$N = mg/\cos\theta$, $F = mg\tan\theta$",
                r"$N = mg$, $F = mg\sin\theta$",
            ],
            misc_codes=(
                "hp_incline_sin_cos_swap",
                "hp_fbd_missing_force",
                "hp_normal_force_dir_err",
            ),
            explanation_zh=r"沿斜面与垂直斜面正交分解重力：垂直斜面 $N = mg\cos\theta$，沿斜面 $F = mg\sin\theta$；当 $\theta \to 0$ 斜面变平时，支持力应趋于 $mg$，下拉趋势应趋于 $0$。极限吻合是必要条件。还要在任意锐角下检查两方向的平衡，例如把 $N$ 恒取为 $mg$ 也能通过水平极限检验，却不能满足一般情形。",
            explanation_en=r"Orthogonal decomposition gives $N=mg\cos\theta$ and $F=mg\sin\theta$, from force balance. The flat limit $\theta\to 0$ is a necessary check. Even $N=mg$ passes this check, yet it fails for acute angles.",
            steps_zh=(
                r"第1步（沿斜面建轴）：$x$ 轴沿斜面，$y$ 轴垂直斜面。",
                "分别画出挡板、斜面对滑块的作用力。把重力投影到这两个方向，注意所求压力的施力物体。",
                "由平衡及相互作用力等大得 $N=mg\\cos\\theta$、$F=mg\\sin\\theta$。当 $\\theta\\to0$，两者分别趋于 $mg$ 和零。",
            ),
        )
    # Force along slope with theta=30 deg: mg*sin30 = m*5 N, N = 5*sqrt(3)*m
    return kc_spec(
        stem_zh=rf"将重为 $G = {m * 10}\text{{ N}}$ 的物块放在倾角 $\theta = 30^\circ$ 的粗糙斜面上且保持静止（$g = 10\text{{ m/s}}^2$）。将物块重力沿斜面和垂直斜面分解，物块受到的静摩擦力 $f$ 与支持力 $F_N$ 为：",
        stem_en=rf"A block of weight $G={m * 10}\text{{ N}}$ sits static on a rough $30^\circ$ incline. Find friction $f$ and normal force $F_N$:",
        correct_zh=rf"$f = {m * 5}\text{{ N}}$，$F_N = {m * 5}\sqrt{{3}}\text{{ N}}$",
        correct_en=rf"$f = {m * 5}\text{{ N}}$, $F_N = {m * 5}\sqrt{{3}}\text{{ N}}$",
        distractors_zh=[
            rf"$f = {m * 5}\sqrt{{3}}\text{{ N}}$，$F_N = {m * 5}\text{{ N}}$",
            rf"$f = {m * 10}\text{{ N}}$，$F_N = {m * 10}\text{{ N}}$",
            rf"$f = {m * 5}\text{{ N}}$，$F_N = {m * 10}\text{{ N}}$",
        ],
        distractors_en=[
            rf"$f = {m * 5}\sqrt{{3}}\text{{ N}}$, $F_N = {m * 5}\text{{ N}}$",
            rf"$f = {m * 10}\text{{ N}}$, $F_N = {m * 10}\text{{ N}}$",
            rf"$f = {m * 5}\text{{ N}}$, $F_N = {m * 10}\text{{ N}}$",
        ],
        misc_codes=("hp_incline_sin_cos_swap", "hp_fbd_missing_force", "hp_normal_force_dir_err"),
        explanation_zh=rf"沿斜面分力 $G_1 = mg\sin 30^\circ = {m * 5}\text{{ N}}$ 由静摩擦力平衡；垂直斜面分力 $G_2 = mg\cos 30^\circ = {m * 5}\sqrt{{3}}\text{{ N}}$ 由支持力平衡（记 $\theta\to 0$ 时支撑分力靠 $\cos\theta\to 1$）。",
        explanation_en=rf"$f = G\sin 30^\circ = {m * 5}\text{{ N}}$ along slope and $F_N = G\cos 30^\circ = {m * 5}\sqrt{{3}}\text{{ N}}$ normal to slope.",
        steps_zh=(
            r"第1步（分解重力）：沿斜面 $G\sin 30^\circ$，垂直斜面 $G\cos 30^\circ$。",
            r"第2步（极限角校验）：$\theta\to 0$ 时 $\cos 0=1$ 对应支持力。",
            rf"第3步（数值代入）：$f = {m * 5}\text{{ N}}$，$F_N = {m * 5}\sqrt{{3}}\text{{ N}}$。",
        ),
    )


def _hp_u03_t01_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    m1 = rng.choice([2, 3])
    m2 = m1 * 2
    if unseen:
        return kc_spec(
            stem_zh=rf"忽略潮汐效应，在自由下落的太空舱内以舱壁为参照，甲物体质量 $m_1 = {m1}\text{{ kg}}$ 静止漂浮，乙物体质量 $m_2 = {m2}\text{{ kg}}$ 以 $10\text{{ m/s}}$ 匀速运动。两物体均未接触舱壁，舱体不转动。关于惯性大小与受力分析，下列说法正确的是：",
            stem_en=rf"In the local frame of a nonrotating, freely falling spacecraft, neglecting tidal effects, object A ($m_1={m1}\text{{ kg}}$) floats at rest while B ($m_2={m2}\text{{ kg}}$) moves uniformly without touching a wall at $10\text{{ m/s}}$. Which statement on inertia is true?",
            correct_zh="乙物体惯性更大，这一比较与失重状态无关",
            correct_en="Object B has greater inertia even in free fall",
            distractors_zh=[
                "同一物体相对舱壁的速率越大，它的惯性越大",
                "甲、乙都处于完全失重状态，因此都没有惯性",
                "乙维持运动说明一定有前向推力维持其速度",
            ],
            distractors_en=[
                "The same object gains inertia as its speed relative to the cabin increases",
                "Both are weightless so neither has inertia",
                "B requires a forward force to keep moving",
            ],
            misc_codes=(
                "hp_inertia_vel_depend_err",
                "hp_over_under_weight_v_a",
                "hp_fbd_missing_force",
            ),
            explanation_zh=r"牛顿第一定律核心：力是改变物体运动状态（产生加速度）的原因，不是维持运动的原因；惯性是一切物体的固有属性，惯性大小仅由质量决定，与速度、受力或失重状态无关。",
            explanation_en=r"Inertia depends solely on mass (not velocity or weightlessness), and force changes motion rather than maintaining it.",
            steps_zh=(
                r"第1步，标出两物体各自的质量，辨认速度是相对谁给出的。",
                r"第2步，比较在相同合力下两者改变速度的难易程度。失重时这个比较还有效吗？",
                r"第3步，乙质量较大，惯性也较大。自由落体中两者都失重，惯性仍在，保持舱内相对匀速运动也无需额外推力。",
            ),
        )
    v_fast = rng.choice([20, 30])
    return kc_spec(
        stem_zh=rf"满载卡车的质量为跑车质量的 {m1} 倍。两车中，跑车以 ${v_fast}\text{{ m/s}}$ 的速率在平直公路上行驶，关于两车的惯性和运动状态，正确的是：",
        stem_en=rf"The loaded truck has {m1} times the mass of the sports car. Compare their inertia if the car travels at ${v_fast}\text{{ m/s}}$:",
        correct_zh="卡车惯性更大，车辆改变速度需要非零合力",
        correct_en="The truck has greater inertia. A change in velocity requires a net force",
        distractors_zh=[
            "只要跑车的速度超过卡车，它的惯性就更大",
            "撤去发动机牵引力后汽车慢慢停下，说明运动需要力来维持",
            "两车停车时都没有惯性，重新启动才获得惯性",
        ],
        distractors_en=[
            "Higher speed gives the sports car greater inertia",
            "Stopping after cutting engine power proves force maintains motion",
            "At rest both lose their inertia until they start moving again",
        ],
        misc_codes=("hp_inertia_vel_depend_err", "hp_fbd_missing_force", "domain_boundary_omitted"),
        explanation_zh=r"牛顿第一定律指出：任何物体都有惯性，惯性大小仅由质量决定（卡车质量大则惯性大，与速度无关）；撤去牵引力汽车停下是滚动阻力、空气阻力等使它减速。",
        explanation_en=r"Mass alone determines inertia regardless of speed; friction slows the car because force changes motion.",
        steps_zh=(
            r"第1步，在相同合力作用下，怎样比较两车改变速度的难易程度？",
            r"第2步，撤去牵引力后，车辆是否还受到阻力？",
            r"第3步，卡车质量较大，惯性较大。改变速度需要合力，撤去牵引力后是阻力使车减速。",
        ),
    )


def _hp_u03_t02_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    theta_str = rng.choice([r"3^\circ", r"5^\circ"])
    if unseen:
        return kc_spec(
            stem_zh=rf"在【实验#4】探究加速度与力、质量关系实验中，某同学将长木板远离滑轮的一端垫高至倾角约 ${theta_str}$ 补偿阻力后，只给原小车加砝码。假设总阻力始终与正压力成正比且比例系数不变，此时是否需要重新调节木板倾角来补偿阻力？",
            stem_en=rf"In the Newton's 2nd Law lab (board tilted ${theta_str}$ to compensate friction), you add masses to the same cart. Assume total resistance remains proportional to the normal force with the same coefficient. Should you re-adjust the tilt angle?",
            correct_zh="不需要重新补偿，阻力和重力沿斜面的分力同比增加",
            correct_en="No new tilt setting is required. Drag and downslope weight scale together",
            distractors_zh=[
                "必须增大倾角，因为阻力增大但重力沿斜面的分力不变",
                "必须把木板调平，质量增加后不再需要重力分力平衡阻力",
                "补偿阻力时应挂上槽码再调倾角直至小车匀速下滑",
            ],
            distractors_en=[
                "Increase the tilt because drag grows but the downslope component of weight is fixed",
                "Level the board because the heavier cart needs no downslope force to offset drag",
                "Adjust with hanging weights attached until the cart moves at constant speed",
            ],
            misc_codes=(
                "hp_incline_sin_cos_swap",
                "hp_static_vs_kinetic_fric",
                "hp_exp_newton2_balance_tilt",
            ),
            explanation_zh=r"题设把总阻力写成 $\mu mg\cos\theta$。平衡条件 $mg\sin\theta=\mu mg\cos\theta$ 可约去质量。实际实验若纸带阻力等不按此比例变化，仍应复查点距。",
            explanation_en=r"Under the stated model, $mg\sin\theta=\mu mg\cos\theta$ reduces to $\tan\theta=\mu$. Recheck dot spacing if tape drag does not scale with load.",
            steps_zh=(
                r"第1步，分别找出重力沿斜面的分力和总阻力的决定因素。",
                r"第2步，倾角不变时，比较加砝码前后两个力各变为原来的几倍。",
                r"第3步，补偿时 $mg\sin\theta = \mu mg\cos\theta$，两边都与质量成正比。按题设模型不需重新补偿，实际实验仍要复核点距。",
            ),
        )
    return kc_spec(
        stem_zh=rf"在【实验#4】“探究加速度与力、质量的关系”中，把远离滑轮的一端垫高，木板倾角约 ${theta_str}$ 进行“补偿阻力（平衡摩擦力）”，关于其操作要求与不过度补偿判据的正确说法是：",
        stem_en=rf"In the Newton's 2nd Law lab, tilting the track by ${theta_str}$ compensates friction. Which operation and criterion are right?",
        correct_zh="不挂槽码，接好纸带并开机。轻推后撤手，若下行打点间距在误差范围内相等，补偿合适",
        correct_en="Without hanging weights but with paper tape attached, release the cart after a gentle push and check that downhill dot spacing is uniform within uncertainty",
        distractors_zh=[
            "应挂着空小盘或槽码调节木板倾角，使小车在轻推后匀速下滑",
            "应调节木板倾角使小车不加推力也能自行加速下滑",
            "连接打点计时器的纸带可在补偿阻力调好后再装上，不影响补偿结果",
        ],
        distractors_en=[
            "Keep a hanging pan or slotted masses attached and adjust the tilt until the cart rolls downhill steadily after a push",
            "Adjust the tilt until the cart accelerates from rest without any initial push down the ramp",
            "Balance the resistance before attaching the tape because connecting the tape will not affect the result",
        ],
        misc_codes=(
            "hp_exp_newton2_balance_tilt",
            "hp_static_vs_kinetic_fric",
            "domain_boundary_omitted",
        ),
        explanation_zh=r"补偿阻力（平衡摩擦力）规范操作：不挂槽码（切忌带重物）、必须连着穿过打点计时器的纸带，轻推小车使之做匀速直线运动（纸带点迹均匀即不过度补偿）。",
        explanation_en=r"Attach the tape, hang no weights, and gently push so ticker-tape dots are evenly spaced (constant velocity).",
        steps_zh=(
            r"第1步，分清正式实验时要测量的牵引力和希望抵消的阻力。哪些部件会带来阻力？",
            r"第2步，手离开小车后，怎样从纸带点距判断下滑方向有没有加速度？",
            r"第3步，不挂槽码，接好纸带并开机，轻推后撤手。下行点距在误差范围内均匀才合适，点距逐渐增大说明补偿过度。",
        ),
    )


def _hp_u03_t02_s4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    m_cart = rng.choice([400, 500])
    m_hang = rng.choice([100, 200])
    t_exact = Fraction(m_cart, m_cart + m_hang)
    if unseen:
        return kc_spec(
            stem_zh=rf"在【实验#4】验证牛顿第二定律中，若小车质量 $M = {m_cart}\text{{ g}}$、所挂槽码总质量 $m = {m_hang}\text{{ g}}$（不再满足 $m \ll M$），已补偿阻力，忽略绳和滑轮的质量、摩擦，测力附件质量计入小车。现欲消除把 $mg$ 当作小车所受绳拉力带来的系统误差，最有效的仪器改进方案是：",
            stem_en=rf"In Newton's 2nd Law lab with cart $M={m_cart}\text{{ g}}$ and weights $m={m_hang}\text{{ g}}$ ($m\ll M$ violated), with friction compensated, an ideal pulley and cord, and sensor mass included in the cart, how can the systematic tension error be eliminated?",
            correct_zh=r"在小车绳端加装力传感器直接测出绳子真实拉力 $T$",
            correct_en=r"Mount a force sensor to measure true rope tension $T$ directly",
            distractors_zh=[
                "只需增大木板倾角补偿阻力即可自动消除系统误差",
                "改用更长纸带即可让绳拉力 $T$ 严格等于 $mg$",
                r"继续用 $mg$ 代替拉力，重复测量取平均即可消除两者的差异",
            ],
            distractors_en=[
                "Increase track tilt to cancel the tension error",
                "Use a longer tape to make $T = mg$",
                "Keep using $mg$ and average repeated trials to eliminate the difference",
            ],
            misc_codes=(
                "hp_exp_newton2_balance_tilt",
                "domain_boundary_omitted",
                "hp_exp_newton2_mass_cond",
            ),
            explanation_zh=rf"细绳真实拉力 $T = \frac{{M}}{{M+m}}mg = {fmt_frac(t_exact)}mg < mg$；加装力传感器可直接测出 $T$，无需用 $mg$ 近似张力。若仍用 $mg$，相对真实值的偏差为 $(mg-T)/T=m/M={fmt_frac(Fraction(m_hang, m_cart))}$。",
            explanation_en=r"True tension is $T=\frac{M}{M+m}mg$; a force sensor measures $T$ directly, eliminating the $m \ll M$ requirement.",
            steps_zh=(
                "单独分析正在加速下落的槽码。绳拉力与重力能否平衡？",
                "先分清小车实际受到的力和实验中用来代替它的量。多做几次取平均能消除这项偏差吗？",
                rf"细绳真实拉力 $T = \frac{{M}}{{M+m}}mg = {fmt_frac(t_exact)}mg < mg$；加装力传感器可直接测出 $T$，无需用 $mg$ 近似张力。若仍用 $mg$，相对真实值的偏差为 $(mg-T)/T=m/M={fmt_frac(Fraction(m_hang, m_cart))}$。",
            ),
        )
    return kc_spec(
        stem_zh=rf"在【实验#4】小车（质量 M，本次 {m_cart} g）与槽码（质量 m，本次 {m_hang} g）串联系统中（设已完成补偿阻力），轻绳不可伸长、滑轮理想，槽码加速下落带动小车沿板运动时，细绳对小车的真实拉力 $T$ 与槽码重力 $mg$ 的一般精确关系和可用重力近似张力的条件是：",
        stem_en=rf"In the cart (M, {m_cart} g this run) + hanging mass (m, {m_hang} g this run) experiment with an ideal cord and pulley after friction compensation, find the general formula for the exact tension $T$ and approximation condition:",
        correct_zh=r"$T = \frac{M}{M + m}mg < mg$；只有满足 $m \ll M$ 时才近似有 $T \approx mg$",
        correct_en=r"$T = \frac{M}{M + m}mg < mg$; $T \approx mg$ holds only when $m \ll M$",
        distractors_zh=[
            r"$T = \frac{m}{M + m}mg$，$M \ll m$ 时才有 $T \approx mg$",
            r"$T = \frac{M + m}{M}mg > mg$；必须使 $m > M$ 才能减小系统误差",
            r"绳拉力 $T$ 与槽码重力 $mg$ 始终严格相等，不受 $m$ 与 $M$ 比值影响",
        ],
        distractors_en=[
            r"$T = \frac{m}{M+m}mg$, approaching $mg$ only for $M \ll m$",
            r"$T = \frac{M+m}{M}mg > mg$",
            "$T = mg$ identically regardless of $m/M$",
        ],
        misc_codes=(
            "hp_exp_newton2_mass_cond",
            "hp_vector_sign_unassigned",
            "domain_boundary_omitted",
        ),
        explanation_zh=r"由整体法得 $a = \frac{mg}{M+m}$，再隔离小车得 $T = Ma = \frac{M}{M+m}mg$；固定 $M$，随 $m$ 增大，$a$-$mg$ 图向下弯曲（实际 $T$ 小于槽码重力），故需 $m \ll M$ 或用传感器测 $T$。",
        explanation_en=r"System acceleration $a = \frac{mg}{M+m}$ gives $T = Ma = \frac{M}{M+m}mg$, approaching $mg$ only when $m \ll M$.",
        steps_zh=(
            "沿绳的两个方向分别取小车和槽码的运动方向为正。它们的加速度大小有什么关系？",
            "隔离槽码列出重力与拉力之差，再对小车列式。消去加速度，比较拉力与槽码重力的比值和 1 的差别。",
            "由 $mg-T=ma$ 与 $T=Ma$ 得 $T=\\frac{M}{M+m}mg<mg$。当 $m\\ll M$ 时，这个系数才接近 1。",
        ),
    )


def _hp_u03_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    m = rng.choice([2, 4])
    if unseen:
        # Horizontal force F = 20*m*cos37? No, pull at 37 deg above horizontal: F = 10*m, cos37=0.8, sin37=0.6, mu=0.5 -> Nx = m*10 - 0.6*10m = 4m, f = 0.5*4m = 2m, Fx = 8m -> a = (8m - 2m)/m = 6
        f_pull = 10 * m
        return kc_spec(
            stem_zh=rf"质量 $m = {m}\text{{ kg}}$ 的物块正沿拉力的水平分量方向滑过动摩擦因数 $\mu = 0.5$ 的水平地面，受到与水平面成 $37^\circ$ 斜向上拉力 $F = {f_pull}\text{{ N}}$ 作用（$\sin 37^\circ = 0.6, \cos 37^\circ = 0.8, g = 10\text{{ m/s}}^2$）。沿水平拉力分量方向取正，求水平加速度 $a$：",
            stem_en=rf"A ${m}\text{{ kg}}$ block ($\mu=0.5$, $g=10\text{{ m/s}}^2$) slides along a level floor in the horizontal direction of the pull. It is pulled at $37^\circ$ above horizontal by $F={f_pull}\text{{ N}}$. Take sine and cosine as 0.6 and 0.8. Find horizontal acceleration, positive along the horizontal component of the pull:",
            correct_zh=r"$6\text{ m/s}^2$",
            correct_en=r"$6\text{ m/s}^2$",
            distractors_zh=[
                r"$3\text{ m/s}^2$",
                r"$8\text{ m/s}^2$",
                r"$1\text{ m/s}^2$",
            ],
            distractors_en=[
                r"$3\text{ m/s}^2$",
                r"$8\text{ m/s}^2$",
                r"$1\text{ m/s}^2$",
            ],
            misc_codes=(
                "hp_normal_force_dir_err",
                "hp_fbd_missing_force",
                "hp_incline_sin_cos_swap",
            ),
            explanation_zh=rf"竖直正交分解 $F_N + F\sin 37^\circ = mg \implies F_N = {4 * m}\text{{ N}}$，$f = \mu F_N = {2 * m}\text{{ N}}$；水平 $F_x = F\cos 37^\circ - f = {6 * m}\text{{ N}}$，故 $a = \frac{{F_x}}{{m}} = 6\text{{ m/s}}^2$。",
            explanation_en=rf"Vertical: $F_N = mg - F\sin 37^\circ = {4 * m}\text{{ N}}$, $f = {2 * m}\text{{ N}}$; horizontal: $a = (F\cos 37^\circ - f)/m = 6\text{{ m/s}}^2$.",
            steps_zh=(
                rf"第1步（列竖直平衡 $F_y=0$）：$F_N = mg - F\sin 37^\circ = {4 * m}\text{{ N}}$。",
                rf"第2步（求滑动摩擦）：$f = 0.5 \times {4 * m} = {2 * m}\text{{ N}}$。",
                rf"第3步（列水平 $F_x=ma_x$）：$a = \frac{{{8 * m} - {2 * m}}}{{{m}}} = 6\text{{ m/s}}^2$。",
            ),
        )
    f_x = rng.choice([6, 12])
    f_y = 8 if f_x == 6 else 16
    f_net = 10 if f_x == 6 else 20
    a_val = f_net / m
    return kc_spec(
        stem_zh=rf"质量 $m = {m}\text{{ kg}}$ 的物体原来静止在光滑水平面上，现同时受到水平向东拉力 $F_1 = {f_x}\text{{ N}}$ 与水平向北拉力 $F_2 = {f_y}\text{{ N}}$ 作用，进行平面多力正交分解求其瞬时加速度大小 $a$：",
        stem_en=rf"On a frictionless horizontal plane, a ${m}\text{{ kg}}$ block initially at rest receives $F_1={f_x}\text{{ N}}$ east and $F_2={f_y}\text{{ N}}$ north. Magnitude of instantaneous acceleration:",
        correct_zh=rf"${a_val:g}\text{{ m/s}}^2$",
        correct_en=rf"${a_val:g}\text{{ m/s}}^2$",
        distractors_zh=[
            rf"${(f_x + f_y) / m:g}\text{{ m/s}}^2$",
            rf"${(f_y - f_x) / m:g}\text{{ m/s}}^2$",
            rf"${f_net}\text{{ m/s}}^2$",
        ],
        distractors_en=[
            rf"${(f_x + f_y) / m:g}\text{{ m/s}}^2$",
            rf"${(f_y - f_x) / m:g}\text{{ m/s}}^2$",
            rf"${f_net}\text{{ m/s}}^2$",
        ],
        misc_codes=(
            "hp_force_parallelogram_err",
            "hp_vector_sign_unassigned",
            "hp_dim_homogeneity_exp_err",
        ),
        explanation_zh=rf"互相垂直的两分力正交合成：$a_x = \frac{{{f_x}}}{{{m}}} = {f_x / m:g}\text{{ m/s}}^2$，$a_y = \frac{{{f_y}}}{{{m}}} = {f_y / m:g}\text{{ m/s}}^2$，总瞬时加速度 $a = \sqrt{{a_x^2 + a_y^2}} = {a_val:g}\text{{ m/s}}^2$。",
        explanation_en=rf"$a_x = {f_x / m:g}$, $a_y = {f_y / m:g}$, so $a = \sqrt{{a_x^2+a_y^2}} = {a_val:g}\text{{ m/s}}^2$.",
        steps_zh=(
            rf"第1步（列两轴分量）：$F_x = {f_x}\text{{ N}}$，$F_y = {f_y}\text{{ N}}$。",
            rf"第2步（矢量合成）：$F_{{\text{{合}}}} = \sqrt{{{f_x}^2 + {f_y}^2}} = {f_net}\text{{ N}}$。",
            rf"第3步（牛顿第二定律）：$a = {f_net}/{m} = {a_val:g}\text{{ m/s}}^2$。",
        ),
    )


def _hp_u03_t04_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        sym_pair = rng.choice(
            [
                ("N", r"\text{kg}\cdot\text{m}/\text{s}^2"),
                ("J", r"\text{kg}\cdot\text{m}^2/\text{s}^2"),
            ]
        )
        unit_sym, decomp = sym_pair
        wrong_decomp = (
            r"\text{kg}\cdot\text{m}^2/\text{s}^2"
            if unit_sym == "N"
            else r"\text{kg}\cdot\text{m}/\text{s}^2"
        )
        return kc_spec(
            stem_zh=rf"在国际单位制（SI）中，用力学 3 个基本单位（$\text{{kg}}, \text{{m}}, \text{{s}}$）表示导出单位「${unit_sym}$」，以下展开完全正确的是：",
            stem_en=rf"Express the SI derived unit '${unit_sym}$' using the 3 mechanical base units ($\text{{kg}}, \text{{m}}, \text{{s}}$):",
            correct_zh=rf"${decomp}$",
            correct_en=rf"${decomp}$",
            distractors_zh=[
                rf"${wrong_decomp}$",
                r"$\text{kg}\cdot\text{m}/\text{s}$",
                r"$\text{g}\cdot\text{cm}/\text{s}^2$",
            ],
            distractors_en=[
                rf"${wrong_decomp}$",
                r"$\text{kg}\cdot\text{m}/\text{s}$",
                r"$\text{g}\cdot\text{cm}/\text{s}^2$",
            ],
            misc_codes=(
                "hp_derived_unit_decomp_err",
                "hp_dim_homogeneity_exp_err",
                "hp_si_base_unit_mix",
            ),
            explanation_zh=r"在国际单位制（SI）中力学基本单位仅为 $\text{kg}, \text{m}, \text{s}$；由 $F=ma$ 得 $1\text{ N} = 1\text{ kg}\cdot\text{m}/\text{s}^2$，由沿位移方向的恒力做功 $W=Fs$ 得 $1\text{ J} = 1\text{ kg}\cdot\text{m}^2/\text{s}^2$。",
            explanation_en=rf"Using SI mechanical base units $\text{{kg}}, \text{{m}}, \text{{s}}$, $1\text{{ {unit_sym}}} = 1{decomp}$.",
            steps_zh=(
                r"第1步（选定基本公式）：由 $F=ma$ 或沿位移方向的恒力做功 $W=Fs$ 建立联系。",
                r"第2步（化为 3 基本单位）：用 $\text{kg}, \text{m}, \text{s}$ 展开。",
                rf"第3步（确认表达）：${decomp}$。",
            ),
        )
    idx = rng.choice([0, 1])
    if idx == 0:
        return kc_spec(
            stem_zh="国际单位制（SI）共有 7 个基本单位，在高中力学中最常用的 3 个基本物理量及其基本单位分别是：",
            stem_en="In the International System (SI), what are the 3 mechanical base quantities and their base units?",
            correct_zh="长度（米 $\\text{m}$）、质量（千克 $\\text{kg}$）、时间（秒 $\\text{s}$）",
            correct_en="Length (m), Mass (kg), Time (s)",
            distractors_zh=[
                "长度（米 $\\text{m}$）、力（牛顿 $\\text{N}$）、时间（秒 $\\text{s}$）",
                "速度（$\\text{m/s}$）、质量（克 $\\text{g}$）、时间（秒 $\\text{s}$）",
                "长度（厘米 $\\text{cm}$）、质量（千克 $\\text{kg}$）、能量（焦耳 $\\text{J}$）",
            ],
            distractors_en=[
                "Length (m), Force (N), Time (s)",
                "Speed (m/s), Mass (g), Time (s)",
                "Length (cm), Mass (kg), Energy (J)",
            ],
            misc_codes=(
                "hp_si_base_unit_mix",
                "hp_derived_unit_decomp_err",
                "hp_dim_homogeneity_exp_err",
            ),
            explanation_zh="国际单位制（SI）7 个基本单位含力学 3 个基本单位：长度米（$\\text{m}$）、质量千克（$\\text{kg}$，非克 $\\text{g}$）、时间秒（$\\text{s}$）；力（$\\text{N}$）和速度（$\\text{m/s}$）均为导出单位。",
            explanation_en="The 3 SI mechanical base units are m (length), kg (mass), and s (time); N and m/s are derived.",
            steps_zh=(
                "先列出描述位置、运动历时和惯性大小的物理量。",
                "检查各量能否由另外两个量导出，并核对质量单位的名称和符号。",
                "长度（米 $\\text{m}$）、质量（千克 $\\text{kg}$）、时间（秒 $\\text{s}$）",
            ),
        )
    return kc_spec(
        stem_zh="以下四组单位中，全部属于国际单位制（SI）7 个基本单位的一组是：",
        stem_en="Which group consists purely of SI base units among the options?",
        correct_zh=r"$\text{kg}$（千克）、$\text{m}$（米）、$\text{s}$（秒）、$\text{A}$（安培）、$\text{K}$（开尔文）",
        correct_en="kg, m, s, A, K",
        distractors_zh=[
            r"$\text{N}$（牛顿）、$\text{kg}$（千克）、$\text{m}$（米）、$\text{s}$（秒）",
            r"$\text{g}$（克）、$\text{m}$（米）、$\text{s}$（秒）、$\text{V}$（伏特）",
            r"$\text{kg}$（千克）、$\text{m/s}$、$\text{A}$（安培）、$\text{J}$（焦耳）",
        ],
        distractors_en=[
            "N, kg, m, s",
            "g, m, s, V",
            "kg, m/s, A, J",
        ],
        misc_codes=(
            "hp_si_base_unit_mix",
            "hp_derived_unit_decomp_err",
            "hp_dim_homogeneity_exp_err",
        ),
        explanation_zh="SI 7 个基本单位为：米 $\\text{m}$、千克 $\\text{kg}$、秒 $\\text{s}$、安培 $\\text{A}$、开尔文 $\\text{K}$、摩尔 $\\text{mol}$、坎德拉 $\\text{cd}$；$\\text{N}, \\text{J}, \\text{V}$ 均属导出单位。",
        explanation_en="SI base units are m, kg, s, A, K, mol, cd; N, J, V are derived.",
        steps_zh=(
            "先把各组中的单位和对应的物理量配对。",
            "检查是否混入由其他单位组合出的导出单位。再看质量用的是否为国际单位制的基本单位。",
            "SI 7 个基本单位为：米 $\\text{m}$、千克 $\\text{kg}$、秒 $\\text{s}$、安培 $\\text{A}$、开尔文 $\\text{K}$、摩尔 $\\text{mol}$、坎德拉 $\\text{cd}$；$\\text{N}, \\text{J}, \\text{V}$ 均属导出单位。",
        ),
    )


def _hp_u03_t04_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        k = rng.choice([2, 6])
        label = "单摆周期" if k == 2 else "黏滞阻力系数"
        if k == 2:
            return kc_spec(
                stem_zh=r"某同学记不清摆长为 $L$ 的单摆在重力加速度 $g$ 下的周期公式，利用量纲分析法检验四个候选公式，下列量纲（单位）合理且为时间单位的是：",
                stem_en="By dimensional analysis on pendulum length $L$ and gravity $g$, which candidate formula for period $T$ has units of time?",
                correct_zh=r"$T = 2\pi\sqrt{\frac{L}{g}}$",
                correct_en=r"$T = 2\pi\sqrt{L/g}$",
                distractors_zh=[
                    r"$T = 2\pi\sqrt{\frac{g}{L}}$",
                    r"$T = 2\pi\sqrt{Lg}$",
                    r"$T = 2\pi\frac{L}{g}$",
                ],
                distractors_en=[
                    r"$T = 2\pi\sqrt{g/L}$",
                    r"$T = 2\pi\sqrt{Lg}$",
                    r"$T = 2\pi L/g$",
                ],
                misc_codes=(
                    "hp_dim_homogeneity_exp_err",
                    "hp_derived_unit_decomp_err",
                    "hp_si_base_unit_mix",
                ),
                explanation_zh=r"用国际单位基本量纲代入：$L$ 单位为 $\text{m}$，$g$ 单位为 $\text{m}/\text{s}^2$，故 $\sqrt{L/g}$ 的量纲恰好为 $\text{s}$，唯一匹配周期 $T$ 的时间量纲。",
                explanation_en=r"Substituting units $\text{m}$ for $L$ and $\text{m/s}^2$ for $g$ gives $\sqrt{L/g}$ in seconds ($\text{s}$).",
                steps_zh=(
                    r"第1步（写出基本单位）：$[L]=\text{m}$， $[g]=\text{m}/\text{s}^2$。",
                    r"第2步（化简消元）：$\sqrt{L/g}$ 单位为 $\text{s}$。",
                    r"第3步（选出唯一合理式）：$2\pi\sqrt{L/g}$。",
                ),
            )
        return kc_spec(
            stem_zh=r"已知流体中球体所受斯托克斯阻力公式为 $F = 6\pi\eta r v$（$r$ 为半径、$v$ 为速率），利用量纲分析法反推黏滞比例常数 $\eta$ 的 SI 基本单位：",
            stem_en=r"Given Stokes drag $F = 6\pi\eta r v$, use dimensional analysis to find the SI unit of proportionality constant $\eta$:",
            correct_zh=r"$\text{kg}/(\text{m}\cdot\text{s})$",
            correct_en=r"$\text{kg}/(\text{m}\cdot\text{s})$",
            distractors_zh=[
                r"$\text{kg}\cdot\text{m}/\text{s}$",
                r"$\text{kg}/(\text{m}\cdot\text{s}^2)$",
                r"$\text{kg}\cdot\text{m}^2/\text{s}^2$",
            ],
            distractors_en=[
                r"$\text{kg}\cdot\text{m}/\text{s}$",
                r"$\text{kg}/(\text{m}\cdot\text{s}^2)$",
                r"$\text{kg}\cdot\text{m}^2/\text{s}^2$",
            ],
            misc_codes=(
                "hp_dim_homogeneity_exp_err",
                "hp_derived_unit_decomp_err",
                "hp_si_base_unit_mix",
            ),
            explanation_zh=r"化归基本单位：$[F] = \text{kg}\cdot\text{m}/\text{s}^2$，$[r] = \text{m}$，$[v] = \text{m}/\text{s}$，故 $[\eta] = \frac{[F]}{[r][v]} = \frac{\text{kg}\cdot\text{m}/\text{s}^2}{\text{m}^2/\text{s}} = \text{kg}/(\text{m}\cdot\text{s})$。",
            explanation_en=r"$[\eta] = \frac{\text{kg}\cdot\text{m/s}^2}{\text{m}\cdot(\text{m/s})} = \text{kg}/(\text{m}\cdot\text{s})$.",
            steps_zh=(
                r"第1步（拆解力单位）：$[F] = \text{kg}\cdot\text{m}/\text{s}^2$。",
                r"第2步（代入反推 $[\eta]$）：$[\eta] = [F]/([r][v])$。",
                r"第3步（消元化简）：$\text{kg}/(\text{m}\cdot\text{s})$。",
            ),
        )
    form = rng.choice([r"F=G\frac{m_1m_2}{r^2}", r"Fr^2=Gm_1m_2"])
    return kc_spec(
        stem_zh=rf"两质点间万有引力满足 ${form}$。其中 $r$ 是间距，$F$ 是引力大小。用 SI 基本单位表示常量 $G$ 的单位，哪项正确？",
        stem_en=rf"For two point masses a distance $r$ apart the gravitational force satisfies ${form}$. Express the unit of $G$ in SI base units.",
        correct_zh=r"$\text{m}^3/(\text{kg}\cdot\text{s}^2)$",
        correct_en=r"$\text{m}^3/(\text{kg}\cdot\text{s}^2)$",
        distractors_zh=[
            r"$\text{m}^2/(\text{kg}\cdot\text{s}^2)$",
            r"$\text{kg}\cdot\text{m}^3/\text{s}^2$",
            r"$\text{m}^3/(\text{kg}^2\cdot\text{s}^2)$",
        ],
        distractors_en=[
            r"$\text{m}^2/(\text{kg}\cdot\text{s}^2)$",
            r"$\text{kg}\cdot\text{m}^3/\text{s}^2$",
            r"$\text{m}^3/(\text{kg}^2\cdot\text{s}^2)$",
        ],
        misc_codes=(
            "hp_dim_homogeneity_exp_err",
            "hp_derived_unit_decomp_err",
            "hp_si_base_unit_mix",
        ),
        explanation_zh=r"反推比例常数单位：$[G] = \frac{[F][r]^2}{[m_1][m_2]} = \frac{(\text{kg}\cdot\text{m}/\text{s}^2)\cdot \text{m}^2}{\text{kg}^2} = \text{m}^3/(\text{kg}\cdot\text{s}^2)$。",
        explanation_en=r"$[G] = \frac{(\text{kg}\cdot\text{m/s}^2)\cdot\text{m}^2}{\text{kg}^2} = \text{m}^3/(\text{kg}\cdot\text{s}^2)$.",
        steps_zh=(
            r"第1步（化力单位）：$[F] = \text{kg}\cdot\text{m}/\text{s}^2$。",
            r"第2步（代入平方反比）：$[G] = [F]\cdot\text{m}^2/\text{kg}^2$。",
            r"第3步（约分整理）：$\text{m}^3/(\text{kg}\cdot\text{s}^2)$。",
        ),
    )


def _hp_u03_t05_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    # 37 deg, sin=0.6, cos=0.8, mu=0.25 -> a_up = 10*(0.6+0.2)=8, a_down = 10*(0.6-0.2)=4 -> a_up/a_down = 2:1, t_up/t_down = 1:sqrt(2)
    choice_idx = rng.choice([0, 1])
    if choice_idx == 0:
        a_up, a_down, mu_s, t_ratio = 8, 4, "0.25", r"1 : \sqrt{2}"
        w_ratio = r"\sqrt{2} : 1"
    else:
        a_up, a_down, mu_s, t_ratio = 10, 2, "0.5", r"1 : \sqrt{5}"
        w_ratio = r"\sqrt{5} : 1"
    if unseen:
        v_up = a_up * 2
        return kc_spec(
            stem_zh=rf"滑块以初速度 $v_0 = {v_up}\text{{ m/s}}$ 沿倾角 $37^\circ$ 的固定粗糙斜面沿最大坡度方向向上滑出（$\mu = {mu_s}$，$\sin 37^\circ = 0.6, \cos 37^\circ = 0.8, g = 10\text{{ m/s}}^2$），到最高点立即返回，设上滑时间 $t_1$ 与从最高点下滑回到出发点所用时间 $t_2$，比较上滑减速与下滑加速过程的时间比 $t_1 : t_2$：",
            stem_en=rf"A block launches up a rough $37^\circ$ incline ($\mu={mu_s}$, take sine and cosine as 0.6 and 0.8) and immediately slides back to the start. Ratio of ascent time $t_1$ to descent time $t_2$:",
            correct_zh=rf"${t_ratio}$",
            correct_en=rf"${t_ratio}$",
            distractors_zh=[
                r"$1 : 1$",
                rf"${w_ratio}$",
                rf"$1 : {a_up // a_down}$",
            ],
            distractors_en=[
                "$1 : 1$",
                rf"${w_ratio}$",
                rf"$1 : {a_up // a_down}$",
            ],
            misc_codes=("hp_fbd_missing_force", "hp_vector_sign_unassigned", "formula_misapplied"),
            explanation_zh=rf"上滑时摩擦力沿斜面向下，$a_{{\text{{上}}}} = g\sin 37^\circ + \mu g\cos 37^\circ = {a_up}\text{{ m/s}}^2$；下滑时摩擦力反向沿斜面向上，$a_{{\text{{下}}}} = g\sin 37^\circ - \mu g\cos 37^\circ = {a_down}\text{{ m/s}}^2$；上滑段从最高点逆向看，两段路程 $x$ 相等，由 $x=\frac{{1}}{{2}}at^2$ 得 $t_1 : t_2 = \sqrt{{a_{{\text{{下}}}}}} : \sqrt{{a_{{\text{{上}}}}}} = {t_ratio}$。",
            explanation_en=rf"$a_{{\text{{up}}}}={a_up}$, $a_{{\text{{down}}}}={a_down}$ in SI units over equal distance $x=\frac{{1}}{{2}}at^2$ gives $t_1:t_2={t_ratio}$.",
            steps_zh=(
                rf"第1步（定摩擦反向）：上滑摩擦向下 $a_1={a_up}\text{{ m/s}}^2$，下滑摩擦向上 $a_2={a_down}\text{{ m/s}}^2$。",
                r"第2步（上滑段逆向看，两段路程相等）：$x = \frac{1}{2}a_1 t_1^2 = \frac{1}{2}a_2 t_2^2$。",
                rf"第3步（开方求时间比）：$t_1 : t_2 = {t_ratio}$。",
            ),
        )
    return kc_spec(
        stem_zh=rf"在固定粗糙斜面上，滑块以一定初速度沿最大坡度方向向上滑行，减速至最高点后立即沿斜面下滑加速（倾角 $37^\circ$，$\mu = {mu_s}$，$\sin 37^\circ = 0.6, \cos 37^\circ = 0.8, g = 10\text{{ m/s}}^2$），则上滑加速度大小 $a_{{\text{{上}}}}$ 与下滑加速度大小 $a_{{\text{{下}}}}$ 分别为：",
        stem_en=rf"On a rough $37^\circ$ incline  ($\mu={mu_s}$, $g=10\,\mathrm{{m/s^2}}$, take sine and cosine as 0.6 and 0.8), a block slides up then back down. Find magnitudes $a_{{\text{{up}}}}$ and $a_{{\text{{down}}}}$:",
        correct_zh=rf"$a_{{\text{{上}}}} = {a_up}\text{{ m/s}}^2$，$a_{{\text{{下}}}} = {a_down}\text{{ m/s}}^2$",
        correct_en=rf"$a_{{\text{{up}}}} = {a_up}\text{{ m/s}}^2$, $a_{{\text{{down}}}} = {a_down}\text{{ m/s}}^2$",
        distractors_zh=[
            rf"$a_{{\text{{上}}}} = {a_down}\text{{ m/s}}^2$，$a_{{\text{{下}}}} = {a_up}\text{{ m/s}}^2$",
            rf"$a_{{\text{{上}}}} = a_{{\text{{下}}}} = {a_up}\text{{ m/s}}^2$",
            r"$a_{\text{上}} = 6\text{ m/s}^2$，$a_{\text{下}} = 6\text{ m/s}^2$",
        ],
        distractors_en=[
            rf"$a_{{\text{{up}}}} = {a_down}\text{{ m/s}}^2$, $a_{{\text{{down}}}} = {a_up}\text{{ m/s}}^2$",
            rf"$a_{{\text{{up}}}} = a_{{\text{{down}}}} = {a_up}\text{{ m/s}}^2$",
            "$6$ and $6$ (frictionless)",
        ],
        misc_codes=(
            "hp_fric_dir_vs_motion_dir",
            "hp_vector_sign_unassigned",
            "hp_fbd_missing_force",
        ),
        explanation_zh=rf"滑动摩擦力永远与相对斜面运动方向相反：上滑减速时 $f$ 沿斜面向下与重力分力同向相加得 $a_{{\text{{上}}}}={a_up}\text{{ m/s}}^2$；下滑加速时 $f$ 沿斜面向上相减得 $a_{{\text{{下}}}}={a_down}\text{{ m/s}}^2$。",
        explanation_en=rf"Friction opposes relative motion along the slope: $a_{{\text{{up}}}}={a_up}\text{{ m/s}}^2$ and $a_{{\text{{down}}}}={a_down}\text{{ m/s}}^2$.",
        steps_zh=(
            "画出上滑、下滑时的受力图。运动反向时，哪些力的方向会改变？",
            "把重力沿斜面分解。在每一段中比较滑动摩擦力与沿斜面的重力分力，再求合力大小。",
            rf"滑动摩擦力永远与相对斜面运动方向相反：上滑减速时 $f$ 沿斜面向下与重力分力同向相加得 $a_{{\text{{上}}}}={a_up}\text{{ m/s}}^2$；下滑加速时 $f$ 沿斜面向上相减得 $a_{{\text{{下}}}}={a_down}\text{{ m/s}}^2$。",
        ),
    )


def _hp_u03_t06_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    v_el = rng.choice([2, 4])
    if unseen:
        return kc_spec(
            stem_zh=rf"当地重力加速度不变，某人站在观光电梯内，只受重力和支持力，电梯当前正以 $v = {v_el}\text{{ m/s}}$ 向上运动并即将停下（减速且人与地板接触，加速度大小小于 $g$），判断此时该人处于超重还是失重状态、实重是否变化：",
            stem_en=rf"A passenger experiences only gravity (constant) and the normal force. The elevator moves upward at ${v_el}\text{{ m/s}}$ while decelerating at less than $g$. Is the passenger experiencing increased or reduced apparent weight, and does true weight change?",
            correct_zh="失重状态；人的实际重力 $mg$ 不变，只是对地板压力变小",
            correct_en="Reduced apparent weight; true weight $mg$ stays unchanged",
            distractors_zh=[
                "超重状态",
                "失重状态，同时人的实际重力 $mg$ 减小了",
                "既不超重也不失重，因为人在电梯中相对静止",
            ],
            distractors_en=[
                "Apparent overweight",
                "Both apparent weight and true weight $mg$ decrease",
                "Normal weight because stationary inside elevator",
            ],
            misc_codes=(
                "hp_over_under_weight_v_a",
                "hp_fbd_missing_force",
                "hp_particle_model_ref_err",
            ),
            explanation_zh="超重与失重本质只看加速度方向不看速度方向：向上减速时加速度方向竖直向下，故处于失重状态；超失重仅改变视重（支持力/压力），实重 $mg$ 不变。",
            explanation_en="Downward acceleration during upward braking reduces the normal force below $mg$. True weight is unchanged here.",
            steps_zh=(
                "电梯向上运动而速度减小。请先在速度图上标出加速度的方向。",
                "人受到的两个竖直力中，哪一个决定体重秤的示数？怎样用合力的方向比较两者大小？",
                "加速度向下，支持力小于重力，人处于失重状态。人对地板的压力减小，重力 $mg$ 不变。",
            ),
        )
    return kc_spec(
        stem_zh=rf"升降机以 $v = {v_el}\text{{ m/s}}$ 的速度向下运动过程中突然制动减速，制动期间乘客与地板保持相对静止，只受重力和支持力。当地重力加速度不变，乘客在减速时处于什么状态：",
        stem_en=rf"A lift moving downward at ${v_el}\text{{ m/s}}$ brakes to a stop with the passenger stationary relative to its floor under gravity and the normal force alone. How does apparent weight compare with true weight during braking?",
        correct_zh="超重状态",
        correct_en="Increased apparent weight",
        distractors_zh=[
            "失重状态",
            "先失重后超重，取决于速度大小",
            "超重说明物体的质量与实际重力均暂时增大",
        ],
        distractors_en=[
            "Reduced apparent weight",
            "It starts below true weight and then rises above it as speed drops",
            "True mass and gravity increase during overweight",
        ],
        misc_codes=("hp_over_under_weight_v_a", "hp_accel_dir_vel_dir_mix", "hp_fbd_missing_force"),
        explanation_zh="乘客只受重力和支持力。电梯向下减速，加速度向上，支持力大于重力，所以乘客超重，实际重力不变。",
        explanation_en="Only acceleration direction matters: upward acceleration implies apparent overweight regardless of downward velocity, and true weight is invariant.",
        steps_zh=(
            r"第1步（判别本质）：超失重仅由加速度方向决定，无关速度方向。",
            r"第2步（确定加速度）：向下减速 $\implies a$ 竖直向上。",
            r"第3步（得出结论）：超重状态，实重不变。",
        ),
    )


def _hp_u03_t06_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    m = rng.choice([50, 60])
    if unseen:
        return kc_spec(
            stem_zh=rf"质量为 $m = {m}\text{{ kg}}$ 的人站在电梯里的台秤上（$g = 10\text{{ m/s}}^2$），在忽略阻力、人与秤一起自由下落的理想模型中，台秤示数和人所受重力分别是多少：",
            stem_en=rf"A ${m}\text{{ kg}}$ passenger stands on a spring scale inside a freely falling elevator ($a = g = 10\text{{ m/s}}^2$). Find the scale reading and the gravitational force magnitude:",
            correct_zh=rf"$0\text{{ N}}$，重力 ${m * 10}\text{{ N}}$",
            correct_en=rf"$0\text{{ N}}$, gravity ${m * 10}\text{{ N}}$",
            distractors_zh=[
                rf"${m * 10}\text{{ N}}$，重力 ${m * 10}\text{{ N}}$",
                rf"${m * 20}\text{{ N}}$，重力 ${m * 10}\text{{ N}}$",
                r"$0\text{ N}$，重力为零",
            ],
            distractors_en=[
                rf"${m * 10}\text{{ N}}$, gravity ${m * 10}\text{{ N}}$",
                rf"${m * 20}\text{{ N}}$, gravity ${m * 10}\text{{ N}}$",
                r"$0\text{ N}$, gravity zero",
            ],
            misc_codes=(
                "hp_over_under_weight_v_a",
                "hp_vector_sign_unassigned",
                "hp_fbd_missing_force",
            ),
            explanation_zh=rf"当向下加速度达到 $a = g$ 时，由 $mg - F_N = ma = mg$ 得台秤支持力（示数）$F_N = 0\text{{ N}}$，这就是完全失重的临界特征，但地球重力 ${m * 10}\text{{ N}}$ 依然存在。",
            explanation_en=r"At $a=g$ downward, $N = m(g-a) = 0\text{ N}$ (complete weightlessness), while true gravity $mg$ persists.",
            steps_zh=(
                "分清秤测到的力和人所受的重力。以向下为正，画出人的受力图。",
                "先保留加速度 $a$ 写出牛顿第二定律，再代入自由落体的加速度。",
                rf"当向下加速度达到 $a = g$ 时，由 $mg - F_N = ma = mg$ 得台秤支持力（示数）$F_N = 0\text{{ N}}$，这就是完全失重的临界特征，但地球重力 ${m * 10}\text{{ N}}$ 依然存在。",
            ),
        )
    a_val = rng.choice([2, 3])
    up_or_down = rng.choice(["up", "down"])
    if up_or_down == "up":
        ans_n = m * (10 + a_val)
        wrong_n = m * (10 - a_val)
        return kc_spec(
            stem_zh=rf"质量 $m = {m}\text{{ kg}}$ 的同学站在电梯弹簧秤（台秤）上（$g = 10\text{{ m/s}}^2$），当电梯以加速度 $a = {a_val}\text{{ m/s}}^2$ 匀加速上升时，定量计算台秤的示数为：",
            stem_en=rf"A ${m}\text{{ kg}}$ student stands on a bathroom scale in an elevator accelerating upward at $a={a_val}\text{{ m/s}}^2$ ($g=10\text{{ m/s}}^2$). Scale reading:",
            correct_zh=rf"${ans_n}\text{{ N}}$",
            correct_en=rf"${ans_n}\text{{ N}}$",
            distractors_zh=[
                rf"${wrong_n}\text{{ N}}$",
                rf"${m * 10}\text{{ N}}$",
                rf"${m * a_val}\text{{ N}}$",
            ],
            distractors_en=[
                rf"${wrong_n}\text{{ N}}$",
                rf"${m * 10}\text{{ N}}$",
                rf"${m * a_val}\text{{ N}}$",
            ],
            misc_codes=(
                "hp_over_under_weight_v_a",
                "hp_accel_dir_vel_dir_mix",
                "hp_fbd_missing_force",
            ),
            explanation_zh=rf"取向上为正方向列方程 $F_N - mg = ma$，故台秤示数 $F_N = m(g + a) = {m}\times(10 + {a_val}) = {ans_n}\text{{ N}}$（超重）。",
            explanation_en=rf"$F_N - mg = ma \implies F_N = m(g+a) = {ans_n}\text{{ N}}$.",
            steps_zh=(
                r"第1步（取加速度方向为正）：设竖直向上为正方向。",
                rf"第2步（列动力学方程）：$F_N - {m * 10} = {m}\times {a_val}$。",
                rf"第3步（求台秤示数）：$F_N = {ans_n}\text{{ N}}$。",
            ),
        )
    ans_n = m * (10 - a_val)
    wrong_n = m * (10 + a_val)
    return kc_spec(
        stem_zh=rf"质量 $m = {m}\text{{ kg}}$ 的物体挂在电梯天花板的弹簧秤上（$g = 10\text{{ m/s}}^2$），若电梯以加速度 $a = {a_val}\text{{ m/s}}^2$ 匀加速下降，定量计算弹簧秤的示数为：",
        stem_en=rf"A ${m}\text{{ kg}}$ mass hangs from a spring scale in an elevator accelerating downward at $a={a_val}\text{{ m/s}}^2$ ($g=10\text{{ m/s}}^2$). Scale reading:",
        correct_zh=rf"${ans_n}\text{{ N}}$",
        correct_en=rf"${ans_n}\text{{ N}}$",
        distractors_zh=[
            rf"${wrong_n}\text{{ N}}$",
            rf"${m * 10}\text{{ N}}$",
            rf"${m * a_val}\text{{ N}}$",
        ],
        distractors_en=[
            rf"${wrong_n}\text{{ N}}$",
            rf"${m * 10}\text{{ N}}$",
            rf"${m * a_val}\text{{ N}}$",
        ],
        misc_codes=("hp_over_under_weight_v_a", "hp_accel_dir_vel_dir_mix", "hp_fbd_missing_force"),
        explanation_zh=rf"取向下为正方向列方程 $mg - T = ma$，得弹簧秤示数 $T = m(g - a) = {m}\times(10 - {a_val}) = {ans_n}\text{{ N}}$（失重）。",
        explanation_en=rf"$mg - T = ma \implies T = m(g-a) = {ans_n}\text{{ N}}$.",
        steps_zh=(
            r"第1步（取加速度方向为正）：设竖直向下为正方向。",
            rf"第2步（列方程）：${m * 10} - T = {m}\times {a_val}$。",
            rf"第3步（求示数）：$T = {ans_n}\text{{ N}}$。",
        ),
    )


def _hp_u03_t07_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    m1 = rng.choice([2, 3])
    m2 = rng.choice([4, 6])
    tot = m1 + m2
    f_val = tot * rng.choice([3, 4])
    f_in = f_val * m2 // tot
    f_wrong = f_val * m1 // tot
    if unseen:
        return kc_spec(
            stem_zh=rf"将质量分别为 $m_1 = {m1}\text{{ kg}}$（在前）和 $m_2 = {m2}\text{{ kg}}$（在后）的两物块用轻绳相连在同一斜面上向上滑动，绳平行斜面且绷紧，两块与斜面的动摩擦因数相同，用平行斜面向上的恒力 $F = {f_val}\text{{ N}}$ 拉 $m_1$，两物块始终一起上滑。绳中张力 $T$ 等于：",
            stem_en=rf"Two blocks ($m_1={m1}\text{{ kg}}$ ahead, $m_2={m2}\text{{ kg}}$ behind) slide uphill with a common kinetic friction coefficient, joined by a taut light rope parallel to the incline. A force along the slope of magnitude $F={f_val}\text{{ N}}$ acts uphill on $m_1$. Both move uphill together. Rope tension $T$:",
            correct_zh=rf"${f_in}\text{{ N}}$",
            correct_en=rf"${f_in}\text{{ N}}$",
            distractors_zh=[
                rf"${f_wrong}\text{{ N}}$",
                rf"${fmt_frac(Fraction(f_val, 2))}\text{{ N}}$",
                "条件不足，必须知道斜面倾角 $\\theta$ 和动摩擦因数 $\\mu$",
            ],
            distractors_en=[
                rf"${f_wrong}\text{{ N}}$",
                rf"${fmt_frac(Fraction(f_val, 2))}\text{{ N}}$",
                "Cannot be determined without $\\theta$ and $\\mu$",
            ],
            misc_codes=(
                "hp_fbd_missing_force",
                "domain_boundary_omitted",
                "hp_incline_sin_cos_swap",
            ),
            explanation_zh=rf"沿斜面滑动时，重力分力和滑动摩擦力均与质量成正比，代入后相应项抵消：$F_{{\text{{内}}}} = \frac{{m_{{\text{{被拖}} }}}}{{m_1+m_2}}F = \frac{{{m2}}}{{{tot}}}\times {f_val} = {f_in}\text{{ N}}$，在两块共同上滑、动摩擦因数相同的条件下不依赖 $\theta, \mu$。",
            explanation_en=rf"On uniform $\mu$ incline, tension follows internal allocation $T = \frac{{m_2}}{{m_1+m_2}}F = {f_in}\text{{ N}}$.",
            steps_zh=(
                r"第1步（整体法求加速度）：$a = \frac{F}{m_1+m_2} - g(\sin\theta+\mu\cos\theta)$。",
                r"第2步（隔离后物体 $m_2$）：$T - m_2 g(\sin\theta+\mu\cos\theta) = m_2 a$。",
                rf"第3步（消元得分配律）：$T = \frac{{{m2}}}{{{tot}}}\times {f_val} = {f_in}\text{{ N}}$。",
            ),
        )
    return kc_spec(
        stem_zh=rf"光滑水平面上两物块 $m_1 = {m1}\text{{ kg}}$ 与 $m_2 = {m2}\text{{ kg}}$ 从左到右依次紧靠在一起，用水平推力 $F = {f_val}\text{{ N}}$ 从左侧向右推 $m_1$，求两物块间的连接体内力（接触弹力）$F_{{\text{{内}}}}$ 为：",
        stem_en=rf"Blocks $m_1={m1}\text{{ kg}}$ (left) and $m_2={m2}\text{{ kg}}$ (right) sit on a smooth floor. A rightward push $F={f_val}\text{{ N}}$ acts on $m_1$. Internal contact force:",
        correct_zh=rf"${f_in}\text{{ N}}$",
        correct_en=rf"${f_in}\text{{ N}}$",
        distractors_zh=[
            rf"${f_wrong}\text{{ N}}$",
            rf"${f_val}\text{{ N}}$",
            rf"${f_val + f_wrong}\text{{ N}}$",
        ],
        distractors_en=[
            rf"${f_wrong}\text{{ N}}$",
            rf"${f_val}\text{{ N}}$",
            rf"${f_val + f_wrong}\text{{ N}}$",
        ],
        misc_codes=("hp_fbd_missing_force", "hp_newton_action_pair", "hp_vector_sign_unassigned"),
        explanation_zh=rf"连接体内力分配律：$F_{{\text{{内}}}} = \frac{{m_{{\text{{被推}}}}}}{{m_1+m_2}}F = \frac{{{m2}}}{{{tot}}}\times {f_val} = {f_in}\text{{ N}}$（整体加速度 $a = {f_val // tot}\text{{ m/s}}^2$，隔离 $m_2$ 即得 $m_2 a = {f_in}\text{{ N}}$）。",
        explanation_en=rf"Internal force allocation $F_{{\text{{int}}}} = \frac{{m_2}}{{m_1+m_2}}F = {f_in}\text{{ N}}$.",
        steps_zh=(
            rf"第1步（整体求加速度）：$a = \frac{{{f_val}}}{{{m1}+{m2}}} = {f_val // tot}\text{{ m/s}}^2$。",
            r"第2步（隔离被推物块 $m_2$）：水平方向只受接触弹力 $F_{\text{内}}$。",
            rf"第3步（内力分配律计算）：$F_{{\text{{内}}}} = {m2}\times {f_val // tot} = {f_in}\text{{ N}}$。",
        ),
    )


def _hp_u03_t08_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    m_ratio = rng.choice([1, 2])
    if unseen:
        # m_top = 1 kg, m_bot = m_ratio kg. Top is suspended by SPRING from ceiling, bottom suspended by ROPE from top!
        # Cut ROPE between top and bottom: bottom free falls a_bot = g = 10 downward; top spring still pulls (1+m_ratio)g upward, top gravity is 1*g -> a_top = m_ratio*g upward!
        a_top = m_ratio * 10
        return kc_spec(
            stem_zh=rf"天花板上通过轻弹簧悬挂质量为 $m_A = 1\text{{ kg}}$ 的小球 $A$，$A$ 下方通过轻绳悬挂质量为 $m_B = {m_ratio}\text{{ kg}}$ 的小球 $B$，系统静止平衡（$g = 10\text{{ m/s}}^2$）。若突然剪断 $A, B$ 之间的轻绳，剪断瞬间两球的加速度大小和方向分别为：",
            stem_en=rf"Ceiling—spring—ball $A$ ($1\text{{ kg}}$)—rope—ball $B$ (${m_ratio}\text{{ kg}}$) hangs at rest ($g=10\text{{ m/s}}^2$). Cut the rope between $A$ and $B$: give the magnitudes and directions of the accelerations of $A$ and $B$ immediately after the cut:",
            correct_zh=rf"$a_A = {a_top}\text{{ m/s}}^2$（向上），$a_B = 10\text{{ m/s}}^2$（向下）",
            correct_en=rf"$a_A = {a_top}\text{{ m/s}}^2$ upward, $a_B = 10\text{{ m/s}}^2$ downward",
            distractors_zh=[
                r"$a_A = 0$，$a_B = 10\text{ m/s}^2$（向下）",
                rf"$a_A = {a_top}\text{{ m/s}}^2$（向下），$a_B = 10\text{{ m/s}}^2$（向下）",
                r"$a_A = 10\text{ m/s}^2$（向上），$a_B = 0$",
            ],
            distractors_en=[
                r"$a_A = 0$, $a_B = 10\text{ m/s}^2$ downward",
                rf"$a_A = {a_top}\text{{ m/s}}^2$ downward, $a_B = 10\text{{ m/s}}^2$ downward",
                r"$a_A = 10\text{ m/s}^2$ upward, $a_B = 0$",
            ],
            misc_codes=(
                "hp_spring_vs_rope_cut",
                "hp_vector_sign_unassigned",
                "hp_fbd_missing_force",
            ),
            explanation_zh=rf"剪断绳瞬间：绳弹力突变归零，故 $B$ 自由落体 $a_B = g = 10\text{{ m/s}}^2$；而弹簧弹力不突变，仍保持平衡时的向上拉力 $(m_A+m_B)g$，对 $A$ 有 $a_A = \frac{{(m_A+m_B)g - m_A g}}{{m_A}} = {a_top}\text{{ m/s}}^2$ 向上。",
            explanation_en=rf"Rope tension drops to $0$ ($a_B=g$), while spring force stays $(m_A+m_B)g$ ($a_A={a_top}\text{{ m/s}}^2$ upward).",
            steps_zh=(
                "绳子被剪断前，弹簧一共承受了哪些物体的重力？",
                "剪断瞬间弹簧的伸长量是否改变？把两球分别隔离，比较剪断前后的受力。",
                rf"剪断绳瞬间：绳弹力突变归零，故 $B$ 自由落体 $a_B = g = 10\text{{ m/s}}^2$；而弹簧弹力不突变，仍保持平衡时的向上拉力 $(m_A+m_B)g$，对 $A$ 有 $a_A = \frac{{(m_A+m_B)g - m_A g}}{{m_A}} = {a_top}\text{{ m/s}}^2$ 向上。",
            ),
        )
    # Ceiling — ROPE — ball A (m) — SPRING — ball B (m_ratio*m). Cut top ROPE!
    # Before cut: spring tension F_sp = m_ratio * m * g. At instant of cutting top rope:
    # B has spring + gravity balanced -> a_B = 0; A has gravity m*g + spring m_ratio*m*g downward -> a_A = (1 + m_ratio)*g!
    a_a = (1 + m_ratio) * 10
    return kc_spec(
        stem_zh=rf"竖直串联“绳-球-弹簧-球”装置静止悬挂：天花板下用轻绳挂球 $A$（质量 $m$），$A$ 下通过轻弹簧挂球 $B$（质量 ${m_ratio}m$，$g = 10\text{{ m/s}}^2$）。若突然剪断最上方细绳，剪断瞬间两球的瞬时加速度大小分别为：",
        stem_en=rf"Ceiling—rope—ball $A$ ($m$)—spring—ball $B$ (${m_ratio}m$) hangs at rest ($g=10\text{{ m/s}}^2$). Cut the top rope: instant accelerations $a_A, a_B$:",
        correct_zh=rf"$a_A = {a_a}\text{{ m/s}}^2$，$a_B = 0$",
        correct_en=rf"$a_A = {a_a}\text{{ m/s}}^2$, $a_B = 0$",
        distractors_zh=[
            r"$a_A = 10\text{ m/s}^2$，$a_B = 10\text{ m/s}^2$",
            rf"$a_A = 10\text{{ m/s}}^2$，$a_B = {a_a}\text{{ m/s}}^2$",
            r"$a_A = 0$，$a_B = 10\text{ m/s}^2$",
        ],
        distractors_en=[
            r"$a_A = 10\text{ m/s}^2$, $a_B = 10\text{ m/s}^2$",
            rf"$a_A = 10\text{{ m/s}}^2$, $a_B = {a_a}\text{{ m/s}}^2$",
            r"$a_A = 0$, $a_B = 10\text{ m/s}^2$",
        ],
        misc_codes=("hp_spring_vs_rope_cut", "hp_newton_action_pair", "hp_fbd_missing_force"),
        explanation_zh=rf"弹簧形变来不及恢复故弹力不突变（仍为 ${m_ratio}mg$）：$B$ 受力不变故 $a_B = 0$；上方细绳拉力瞬时消失，$A$ 受向下重力 $mg$ 和向下弹簧拉力 ${m_ratio}mg$，故 $a_A = (1+{m_ratio})g = {a_a}\text{{ m/s}}^2$。",
        explanation_en=rf"Spring force cannot jump instantaneously, keeping $B$ in balance ($a_B=0$) while pulling $A$ down so $a_A = (1+{m_ratio})g = {a_a}\text{{ m/s}}^2$.",
        steps_zh=(
            "由剪断前下球的平衡条件求弹簧拉力。",
            "比较剪断后瞬间绳和弹簧的状态。分别画两球的受力图，判断它们的合力有没有改变。",
            rf"弹簧形变来不及恢复故弹力不突变（仍为 ${m_ratio}mg$）：$B$ 受力不变故 $a_B = 0$；上方细绳拉力瞬时消失，$A$ 受向下重力 $mg$ 和向下弹簧拉力 ${m_ratio}mg$，故 $a_A = (1+{m_ratio})g = {a_a}\text{{ m/s}}^2$。",
        ),
    )


def _hp_u03_t08_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    theta_deg, cos_v, sin_v = rng.choice(
        [(30, r"\frac{\sqrt{3}}{2}", r"\frac{1}{2}"), (37, "0.8", "0.6"), (53, "0.6", "0.8")]
    )
    if unseen:
        # Smooth incline with block held by perpendicular wall (or horizontal rope). Let's use horizontal rope OR spring along slope!
        # Let's use smooth incline with wall at bottom: wait, removal of baffle means a = g sin theta!
        # Let's use tilted rope + horizontal spring holding ball of mass m in equilibrium! Cut horizontal spring -> perpendicular to rope a = g sin theta! Wait: before cut, T_rope = mg / cos theta, F_spring = mg tan theta.
        # Cut HORIZONTAL ROPE vs SPRING: if held by horizontal spring and tilted rope (angle theta with vertical):
        # Cut SPRING: ball is constrained on rope (circle), radial balanced? Wait: after cut, v=0 so centripetal v^2/L=0, T_rope changes instantaneously to mg cos theta! Net force = mg sin theta perpendicular to rope!
        # Cut ROPE (spring force stays mg tan theta horizontal, plus gravity mg downward -> resultant is mg / cos theta!).
        return kc_spec(
            stem_zh=rf"质量为 $m$ 的小球用轻弹簧水平拉住，并用与竖直方向成 $\theta = {theta_deg}^\circ$ 角的细绳斜拉悬吊静止（重力加速度为 $g$）。若突然剪断细绳，剪断瞬间小球的瞬时加速度大小为：",
            stem_en=rf"A ball ($m$) is held at rest by a horizontal spring and a rope at angle $\theta={theta_deg}^\circ$ to the vertical. If the rope is cut, find instant acceleration:",
            correct_zh=rf"$\frac{{g}}{{\cos {theta_deg}^\circ}}$",
            correct_en=rf"$g / \cos {theta_deg}^\circ$",
            distractors_zh=[
                rf"$g\sin {theta_deg}^\circ$",
                rf"$g\tan {theta_deg}^\circ$",
                rf"$g\cos {theta_deg}^\circ$",
            ],
            distractors_en=[
                rf"$g\sin {theta_deg}^\circ$",
                rf"$g\tan {theta_deg}^\circ$",
                rf"$g\cos {theta_deg}^\circ$",
            ],
            misc_codes=("hp_spring_vs_rope_cut", "hp_fbd_missing_force", "hp_incline_sin_cos_swap"),
            explanation_zh=rf"剪前平衡：绳拉力 $T = \frac{{mg}}{{\cos\theta}}$ 与弹簧力、重力三力合为零；剪断细绳时弹簧力不变，因此重力与弹簧力的合力大小必等于原绳拉力 $T = \frac{{mg}}{{\cos\theta}}$（方向与原绳拉力相反），故 $a = \frac{{g}}{{\cos {theta_deg}^\circ}}$。",
            explanation_en=rf"Equilibrium gave $T = mg/\cos\theta$; cutting the rope leaves spring + gravity uncompensated, giving $a = T/m = g/\cos {theta_deg}^\circ$.",
            steps_zh=(
                r"第1步（剪前三力平衡）：绳拉力 $T = mg/\cos\theta$ 平衡重力与弹簧力合力。",
                r"第2步（判谁突变）：细绳弹力突变归零，弹簧与重力均不变。",
                rf"第3步（求瞬间加速度）：合力大小等于 $T \implies a = g/\cos {theta_deg}^\circ$。",
            ),
        )
    # Smooth incline of angle theta with ball held by horizontal spring (or baffle removal)
    # Wait: baffle on smooth incline (angle 30/37/53) -> wait check name_zh: "倾斜绳-弹簧复合悬吊与光滑斜面撤去挡板瞬时加速度分解"
    return kc_spec(
        stem_zh=rf"一小球用轻弹簧水平拉住并用与竖直方向成 $\theta = {theta_deg}^\circ$ 角的不可伸长的轻绳斜挂静止。若使水平弹簧与球立即脱离（保留细绳，绳上端固定，脱开无冲击，球速仍为零），小球瞬时加速度大小为：",
        stem_en=rf"A ball ($m$) rests via a horizontal spring and a taut inextensible rope suspended from a fixed point at $\theta={theta_deg}^\circ$ to vertical. If the spring is suddenly detached, find instant acceleration:",
        correct_zh=rf"$g\sin {theta_deg}^\circ$",
        correct_en=rf"$g\sin {theta_deg}^\circ$",
        distractors_zh=[
            rf"$g\tan {theta_deg}^\circ$",
            rf"$\frac{{g}}{{\cos {theta_deg}^\circ}}$",
            r"$0$",
        ],
        distractors_en=[
            rf"$g\tan {theta_deg}^\circ$",
            rf"$g / \cos {theta_deg}^\circ$",
            "$0$",
        ],
        misc_codes=("hp_incline_sin_cos_swap", "hp_spring_vs_rope_cut", "hp_fbd_missing_force"),
        explanation_zh=rf"弹簧与球刚脱离时，细绳对小球的拉力可以突变！脱开瞬间小球的切向速度 $v=0$，沿绳方向的合力为零，即 $T' = mg\cos\theta$，切向净力为 $mg\sin\theta$，故 $a = g\sin {theta_deg}^\circ$。",
        explanation_en=rf"When the spring is detached, rope tension jumps instantaneously to $mg\cos\theta$, leaving net tangential force $mg\sin\theta \implies a=g\sin {theta_deg}^\circ$.",
        steps_zh=(
            r"第1步（定绳弹力可突变）：不能沿用脱开前的绳拉力，应按脱开后的约束重求。",
            r"第2步（正交分解重力）：沿绳 $mg\cos\theta$ 被新绳拉力平衡。",
            rf"第3步（求切向加速度）：$a = g\sin {theta_deg}^\circ$。",
        ),
    )


def _hp_u03_t09_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    v_belt = rng.choice([4, 6])
    mu = rng.choice([Fraction(2, 10), Fraction(4, 10)])
    if (v_belt, mu) == (4, Fraction(2, 10)):
        a_b, t_eq, x_blk, x_belt, scratch = 2, 2, 4, 8, 4
    elif (v_belt, mu) == (4, Fraction(4, 10)):
        a_b, t_eq, x_blk, x_belt, scratch = 4, 1, 2, 4, 2
    elif (v_belt, mu) == (6, Fraction(2, 10)):
        a_b, t_eq, x_blk, x_belt, scratch = 2, 3, 9, 18, 9
    else:
        a_b, t_eq, x_blk, x_belt, scratch = 4, Fraction(3, 2), Fraction(9, 2), 9, Fraction(9, 2)
    if unseen:
        # Block slides onto belt with higher speed and slows until both speeds agree.
        t_u = rng.choice([2, 4])
        v0 = v_belt + a_b * t_u
        x_blk_u = (v0 + v_belt) * t_u // 2
        x_belt_u = v_belt * t_u
        scr_u = x_blk_u - x_belt_u
        return kc_spec(
            stem_zh=rf"水平传送带以 $v = {v_belt}\text{{ m/s}}$ 向右匀速运行（$\mu = {float(mu):.1f}$，$g = 10\text{{ m/s}}^2$），一滑块以更大初速度 $v_0 = {v0}\text{{ m/s}}$ 向右从左端滑上传送带（设传送带足够长），求达共速时间及皮带划痕长度（相对位移大小）：",
            stem_en=rf"A block moves right onto a long right-moving horizontal belt ($v={v_belt}\text{{ m/s}}$, $\mu={float(mu):.1f}$, $g=10\text{{ m/s}}^2$) at faster speed $v_0={v0}\text{{ m/s}}$. Find equalization time and belt scratch length:",
            correct_zh=rf"共速时间 ${t_u}\text{{ s}}$，划痕长度 ${scr_u}\text{{ m}}$",
            correct_en=rf"Time ${t_u}\text{{ s}}$, scratch length ${scr_u}\text{{ m}}$",
            distractors_zh=[
                rf"共速时间 ${t_u}\text{{ s}}$，划痕长度 ${x_blk_u}\text{{ m}}$",
                rf"共速时间 ${t_u}\text{{ s}}$，划痕长度 ${x_blk_u + x_belt_u}\text{{ m}}$",
                rf"共速时间 ${t_u // 2}\text{{ s}}$，划痕长度 ${scr_u // 2}\text{{ m}}$",
            ],
            distractors_en=[
                rf"Time ${t_u}\text{{ s}}$, scratch ${x_blk_u}\text{{ m}}$",
                rf"Time ${t_u}\text{{ s}}$, scratch ${x_blk_u + x_belt_u}\text{{ m}}$",
                rf"Time ${t_u // 2}\text{{ s}}$, scratch ${scr_u // 2}\text{{ m}}$",
            ],
            misc_codes=(
                "hp_conveyor_scratch_vs_disp",
                "hp_disp_vs_dist_scalar_err",
                "formula_misapplied",
            ),
            explanation_zh=rf"滑块加速度向左，大小为 $a = \mu g = {a_b}\text{{ m/s}}^2$，共速时间 $t = \frac{{{v0} - {v_belt}}}{{{a_b}}} = {t_u}\text{{ s}}$；对地位移 $x_{{\text{{块}}}} = {x_blk_u}\text{{ m}}$，传送带位移 $x_{{\text{{带}}}} = {x_belt_u}\text{{ m}}$，划痕是相对位移 $\Delta x = x_{{\text{{块}}}} - x_{{\text{{带}}}} = {scr_u}\text{{ m}}$。",
            explanation_en=rf"Leftward acceleration of magnitude $a=\mu g={a_b}\text{{ m/s}}^2$ yields $t={t_u}\text{{ s}}$, block displacement ${x_blk_u}\text{{ m}}$, belt ${x_belt_u}\text{{ m}}$, scratch $\Delta x = {scr_u}\text{{ m}}$.",
            steps_zh=(
                "先判断滑块相对带面的运动方向，写出滑块的加速度。",
                "用末速度相等的条件确定滑动时长。分别求出这段时间内滑块和带面的对地位移，再比较两者。",
                rf"滑块加速度向左，大小为 $a = \mu g = {a_b}\text{{ m/s}}^2$，共速时间 $t = \frac{{{v0} - {v_belt}}}{{{a_b}}} = {t_u}\text{{ s}}$；对地位移 $x_{{\text{{块}}}} = {x_blk_u}\text{{ m}}$，传送带位移 $x_{{\text{{带}}}} = {x_belt_u}\text{{ m}}$，划痕是相对位移 $\Delta x = x_{{\text{{块}}}} - x_{{\text{{带}}}} = {scr_u}\text{{ m}}$。",
            ),
        )
    t_s = fmt_frac(Fraction(t_eq)) if isinstance(t_eq, Fraction) else str(t_eq)
    xb_s = fmt_frac(Fraction(x_blk)) if isinstance(x_blk, Fraction) else str(x_blk)
    sc_s = fmt_frac(Fraction(scratch)) if isinstance(scratch, Fraction) else str(scratch)
    return kc_spec(
        stem_zh=rf"足够长的水平传送带以速度 $v = {v_belt}\text{{ m/s}}$ 向右匀速运行，将一初速度为零的滑块轻放在传送带左端（$\mu = {float(mu):.1f}$，$g = 10\text{{ m/s}}^2$），求共速时间、到首次共速时滑块的对地位移以及皮带划痕长度分别是：",
        stem_en=rf"A block is gently placed ($v_0=0$) onto a long right-moving horizontal belt with $g=10\,\mathrm{{m/s^2}}$ ($v={v_belt}\text{{ m/s}}$, $\mu={float(mu):.1f}$). Find the time to match the belt, block displacement up to then, and scratch length:",
        correct_zh=rf"共速时间 ${t_s}\text{{ s}}$，对地位移 ${xb_s}\text{{ m}}$，划痕长度 ${sc_s}\text{{ m}}$",
        correct_en=rf"Time ${t_s}\text{{ s}}$, block disp ${xb_s}\text{{ m}}$, scratch ${sc_s}\text{{ m}}$",
        distractors_zh=[
            rf"共速时间 ${t_s}\text{{ s}}$，对地位移 ${xb_s}\text{{ m}}$，划痕长度 ${x_belt}\text{{ m}}$",
            rf"共速时间 ${fmt_frac(2 * Fraction(t_eq))}\text{{ s}}$，对地位移 ${x_belt}\text{{ m}}$，划痕长度 ${sc_s}\text{{ m}}$",
            rf"共速时间 ${t_s}\text{{ s}}$，对地位移 ${xb_s}\text{{ m}}$，划痕长度 $0\text{{ m}}$",
        ],
        distractors_en=[
            rf"Time ${t_s}\text{{ s}}$, block ${xb_s}\text{{ m}}$, scratch ${x_belt}\text{{ m}}$",
            rf"Time ${fmt_frac(2 * Fraction(t_eq))}\text{{ s}}$, block ${x_belt}\text{{ m}}$, scratch ${sc_s}\text{{ m}}$",
            rf"Time ${t_s}\text{{ s}}$, block ${xb_s}\text{{ m}}$, scratch $0\text{{ m}}$",
        ],
        misc_codes=(
            "hp_conveyor_scratch_vs_disp",
            "hp_kinematics_avg_v_err",
            "hp_conveyor_crit_fric_err",
        ),
        explanation_zh=rf"滑块加速度 $a = \mu g = {a_b}\text{{ m/s}}^2$，共速时间 $t = v/a = {t_s}\text{{ s}}$；对地位移 $x_{{\text{{块}}}} = \frac{{1}}{{2}}vt = {xb_s}\text{{ m}}$，皮带位移 $x_{{\text{{带}}}} = vt = {x_belt}\text{{ m}}$，划痕即相对位移 $|x_{{\text{{带}}}} - x_{{\text{{块}}}}| = {sc_s}\text{{ m}}$。",
        explanation_en=rf"$a=\mu g={a_b}\text{{ m/s}}^2$ gives $t={t_s}\text{{ s}}$, block displacement ${xb_s}\text{{ m}}$, belt ${x_belt}\text{{ m}}$, scratch ${sc_s}\text{{ m}}$.",
        steps_zh=(
            "以地面为参考系，画出滑块和带面在首次共速前的速度图线。",
            "交点的横坐标表示什么？分别求两条图线下的面积，再判断哪一项对应划痕。",
            rf"滑块加速度 $a = \mu g = {a_b}\text{{ m/s}}^2$，共速时间 $t = v/a = {t_s}\text{{ s}}$；对地位移 $x_{{\text{{块}}}} = \frac{{1}}{{2}}vt = {xb_s}\text{{ m}}$，皮带位移 $x_{{\text{{带}}}} = vt = {x_belt}\text{{ m}}$，划痕即相对位移 $|x_{{\text{{带}}}} - x_{{\text{{块}}}}| = {sc_s}\text{{ m}}$。",
        ),
    )


def _hp_u03_t09_s4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    theta_deg, tan_val = rng.choice([(37, "0.75"), (53, "1.33")])
    if unseen:
        # Upward inclined belt (or downward with v0=0)! Let's ask downward belt from top (v0=0) when mu < tan theta:
        # Stage 1: v_block < v_belt -> friction is DOWNWARD! a1 = g sin theta + mu g cos theta
        # Stage 2: v_block > v_belt -> friction flips UPWARD! a2 = g sin theta - mu g cos theta (> 0 because mu < tan theta)!
        return kc_spec(
            stem_zh=rf"带面沿斜坡匀速向下的长传送带倾角 $\theta = {theta_deg}^\circ$，静、动摩擦因数均为 $\mu$，且 $0<\mu<\tan\theta$（$\tan\theta\approx {tan_val}$）。将一滑块在顶端由静止轻放上去，取沿斜面向下为正，滑块共速前、后的加速度分别怎样？",
            stem_en=rf"A block is released from rest at the top of a long conveyor belt running downhill at constant speed ($\theta={theta_deg}^\circ$, $0<\mu_s=\mu_k=\mu < \tan\theta$). Taking downhill as positive, what are the accelerations just before and just after speed matching?",
            correct_zh="共速前摩擦向下助推加速 $a_1 = g\\sin\\theta + \\mu g\\cos\\theta$；共速后继续向下加速，摩擦反转为向上阻碍 $a_2 = g\\sin\\theta - \\mu g\\cos\\theta > 0$",
            correct_en="Before matching: $a_1 = g\\sin\\theta + \\mu g\\cos\\theta$; after matching: friction flips upward so $a_2 = g\\sin\\theta - \\mu g\\cos\\theta > 0$",
            distractors_zh=[
                "共速前摩擦向下，$a_1 = g\\sin\\theta + \\mu g\\cos\\theta$；共速后静摩擦平衡重力沿斜面的分力，随带匀速下滑，$a_2=0$",
                "共速前摩擦向下，$a_1 = g\\sin\\theta + \\mu g\\cos\\theta$；共速后摩擦仍向下，$a_2 = g\\sin\\theta + \\mu g\\cos\\theta$",
                "共速前摩擦向下，$a_1 = g\\cos\\theta + \\mu g\\sin\\theta$；共速后摩擦向上，$a_2 = g\\cos\\theta - \\mu g\\sin\\theta$",
            ],
            distractors_en=[
                "Before matching: $a_1 = g\\sin\\theta + \\mu g\\cos\\theta$; after matching: static friction holds the block at belt speed, $a_2=0$",
                "Before matching: $a_1 = g\\sin\\theta + \\mu g\\cos\\theta$; after matching: friction stays downhill, $a_2 = g\\sin\\theta + \\mu g\\cos\\theta$",
                "Before matching: $a_1 = g\\cos\\theta + \\mu g\\sin\\theta$; after matching: friction points uphill, $a_2 = g\\cos\\theta - \\mu g\\sin\\theta$",
            ],
            misc_codes=(
                "hp_conveyor_crit_fric_err",
                "hp_fric_dir_vs_motion_dir",
                "hp_incline_sin_cos_swap",
            ),
            explanation_zh=r"临界判据比较 $\mu$ 与 $\tan\theta$：共速瞬间因 $\mu < \tan\theta$ 即 $\mu g\cos\theta < g\sin\theta$，静摩擦无法锁住重力下滑分力，滑块将继续超越皮带速度，滑动摩擦力方向立即由沿斜面向下反转为沿斜面向上！",
            explanation_en=r"Because $\mu < \tan\theta$, static friction cannot hold the block at belt speed; it accelerates past the belt with flipped upward friction.",
            steps_zh=(
                r"第1步，以带面为参照，刚放上去的滑块往哪边滑？摩擦力应阻碍哪种运动？",
                r"第2步，假设滑块能与带面一起匀速运动，求所需的静摩擦力，再跟它的上限比较。",
                r"第3步，初始摩擦沿斜面向下，$a_1=g\sin\theta+\mu g\cos\theta$。所需静摩擦超过上限，滑块超前，摩擦转向斜面上方，$a_2=g\sin\theta-\mu g\cos\theta>0$。",
            ),
        )
    return kc_spec(
        stem_zh=rf"倾角 $\theta = {theta_deg}^\circ$（$\tan\theta \approx {tan_val}$）的倾斜传送带向下匀速运行，静、动摩擦因数均为 $\mu>0$。滑块从顶端无初速放上传送带达共速时，判定“共速后能否随传送带一起匀速运动”的临界条件及 $\mu \ge \tan\theta$ 与 $\mu < \tan\theta$ 的核心区别是：",
        stem_en=rf"Let $\mu_s=\mu_k=\mu>0$. For a block released at the top of a downward $\theta={theta_deg}^\circ$ conveyor belt, what is the critical criterion distinguishing $\mu \ge \tan\theta$ vs $\mu < \tan\theta$ after speed matching?",
        correct_zh="$\\mu \\ge \\tan\\theta$ 时共速后保持匀速；$\\mu < \\tan\\theta$ 时共速后继续以 $a_2 = g\\sin\\theta - \\mu g\\cos\\theta$ 加速下滑",
        correct_en="If $\\mu \\ge \\tan\\theta$, $a=0$; if $\\mu < \\tan\\theta$, accelerates at $a_2 = g\\sin\\theta - \\mu g\\cos\\theta$",
        distractors_zh=[
            "$\\mu \\ge \\tan\\theta$ 和 $\\mu < \\tan\\theta$ 时，共速后都由静摩擦平衡下滑分力，$a_2=0$",
            "$\\mu \\ge \\sin\\theta$ 时共速后匀速；$\\mu < \\sin\\theta$ 时以 $a_2=g\\sin\\theta-\\mu g$ 加速下滑",
            "$\\mu \\ge \\tan\\theta$ 时共速后匀速；$\\mu < \\tan\\theta$ 时摩擦仍向下，以 $a_2=g\\sin\\theta+\\mu g\\cos\\theta$ 加速",
        ],
        distractors_en=[
            "For both $\\mu \\ge \\tan\\theta$ and $\\mu < \\tan\\theta$, static friction balances the downslope weight after matching, $a_2=0$",
            "If $\\mu \\ge \\sin\\theta$, $a=0$; if $\\mu < \\sin\\theta$, accelerates at $a_2=g\\sin\\theta-\\mu g$",
            "If $\\mu \\ge \\tan\\theta$, $a=0$; if $\\mu < \\tan\\theta$, friction stays downhill and $a_2=g\\sin\\theta+\\mu g\\cos\\theta$",
        ],
        misc_codes=(
            "hp_conveyor_crit_fric_err",
            "hp_incline_sin_cos_swap",
            "hp_fric_dir_vs_motion_dir",
        ),
        explanation_zh=r"倾斜传送带共速临界方程为 $mg\sin\theta \le \mu mg\cos\theta \iff \mu \ge \tan\theta$：满足该式时静摩擦足够平衡下滑分力而保持匀速；否则加速且摩擦突变方向。",
        explanation_en=r"Critical balance $mg\sin\theta \le \mu mg\cos\theta \iff \mu \ge \tan\theta$ determines whether static friction locks the block to the belt.",
        steps_zh=(
            r"第1步（检查相对静止条件）：所需静摩擦力不能超过最大静摩擦力。",
            r"第2步，若所需静摩擦超过上限，滑块相对带面向哪边滑？怎样确定滑动摩擦的方向？",
            r"第3步，$mg\sin\theta \le \mu mg\cos\theta$ 即 $\mu\ge\tan\theta$ 时能保持匀速。否则摩擦转向斜面上方，滑块以 $g\sin\theta-\mu g\cos\theta$ 加速下滑。",
        ),
    )


def _hp_u03_t10_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    # Smooth floor, block m1 on top of plank m2, friction mu between them. Force F applied on TOP block m1 vs BOTTOM plank m2!
    m1 = rng.choice([2, 3])
    m2 = rng.choice([4, 6])
    mu = Fraction(3, 10)
    if unseen:
        # Pull BOTTOM plank m2! Top block max accel = mu * g = 3 m/s^2.
        # Critical force F_c = (m1 + m2) * mu * g!
        f_crit = (m1 + m2) * 3
        f_w1 = fmt_frac(Fraction(m1 * 3 * (m1 + m2), m2))
        return kc_spec(
            stem_zh=rf"光滑水平地面上放一质量为 $M = {m2}\text{{ kg}}$ 的长木板，木板上叠放质量为 $m = {m1}\text{{ kg}}$ 的滑块，滑块与木板间静摩擦因数为 $\mu = 0.3$（$g = 10\text{{ m/s}}^2$）。若改用水平拉力 $F$ 拉下方的木板，两物体恰好达到静摩擦上限时的临界力 $F_c$ 为：",
            stem_en=rf"Block $m={m1}\text{{ kg}}$ sits on plank $M={m2}\text{{ kg}}$ on a smooth floor (static coefficient $\mu_s=0.3$, $g=10\text{{ m/s}}^2$). Pulling the lower plank by $F$, find critical slip force $F_c$:",
            correct_zh=rf"${f_crit}\text{{ N}}$",
            correct_en=rf"${f_crit}\text{{ N}}$",
            distractors_zh=[
                rf"${f_w1}\text{{ N}}$",
                rf"${m1 * 3}\text{{ N}}$",
                rf"${f_crit + 3 * m1}\text{{ N}}$",
            ],
            distractors_en=[
                rf"${f_w1}\text{{ N}}$",
                rf"${m1 * 3}\text{{ N}}$",
                rf"${f_crit + 3 * m1}\text{{ N}}$",
            ],
            misc_codes=(
                "hp_fbd_missing_force",
                "hp_plank_block_rel_slip_crit",
                "hp_vector_sign_unassigned",
            ),
            explanation_zh=rf"拉下方木板时，决定最大共速加速度的是仅由摩擦力带动的滑块 $m$：$a_{{\max}} = \frac{{\mu mg}}{{m}} = \mu g = 3\text{{ m/s}}^2$；整体法得临界力 $F_c = (m + M)a_{{\max}} = ({m1}+{m2})\times 3 = {f_crit}\text{{ N}}$。",
            explanation_en=rf"Pulling the bottom plank limits top block's acceleration to $a_{{\max}}=\mu g=3\text{{ m/s}}^2$, so $F_c=(m+M)a_{{\max}}={f_crit}\text{{ N}}$.",
            steps_zh=(
                r"第1步（找被动受力体滑块）：仅靠摩擦提供加速度，$a_{\max} = \mu g = 3\text{ m/s}^2$。",
                r"第2步（用整体法推临界力）：$F_c = (m + M)a_{\max}$。",
                rf"第3步（代值）：$F_c = ({m1} + {m2})\times 3 = {f_crit}\text{{ N}}$。",
            ),
        )
    # Pull TOP block m1! Bottom plank M receives friction f_max = mu*m*g, so a_max = (mu*m*g)/M!
    # F_c = (m + M) * a_max = mu * m * g * (m + M) / M!
    # With m1 in {2, 3}, m2 in {4, 6}, mu=0.3: let's pick clean pairs -> m1=2, m2=4 -> a_max=1.5, Fc=9; m1=2, m2=6 -> a_max=1, Fc=8; m1=3, m2=6 -> a_max=1.5, Fc=13.5 -> Fraction!
    a_max = Fraction(3 * m1, m2)
    f_crit = (m1 + m2) * a_max
    return kc_spec(
        stem_zh=rf"光滑水平地面上放一质量为 $M = {m2}\text{{ kg}}$ 的长木板，木板上叠放质量为 $m = {m1}\text{{ kg}}$ 的滑块（滑块与木板间静摩擦因数 $\mu = 0.3$，$g = 10\text{{ m/s}}^2$）。若用水平拉力 $F$ 拉上方的滑块，求光滑地面板块恰好达到静摩擦上限时的临界力 $F_c$：",
        stem_en=rf"Block $m={m1}\text{{ kg}}$ rests on plank $M={m2}\text{{ kg}}$ on a smooth floor (static coefficient $\mu_s=0.3$, $g=10\text{{ m/s}}^2$). Pulling the upper block by $F$, find critical slip force $F_c$:",
        correct_zh=rf"${fmt_frac(f_crit)}\text{{ N}}$",
        correct_en=rf"${fmt_frac(f_crit)}\text{{ N}}$",
        distractors_zh=[
            rf"${3 * m1}\text{{ N}}$",
            rf"${3 * (m1 + m2)}\text{{ N}}$",
            rf"${3 * m2}\text{{ N}}$",
        ],
        distractors_en=[
            rf"${3 * m1}\text{{ N}}$",
            rf"${3 * (m1 + m2)}\text{{ N}}$",
            rf"${3 * m2}\text{{ N}}$",
        ],
        misc_codes=(
            "hp_plank_block_rel_slip_crit",
            "hp_fbd_missing_force",
            "hp_static_vs_kinetic_fric",
        ),
        explanation_zh=rf"拉上方滑块时，被动靠摩擦加速的是下方木板 $M$：木板最大加速度 $a_{{\max}} = \frac{{\mu mg}}{{M}} = {fmt_frac(a_max)}\text{{ m/s}}^2$，整体代入得临界力 $F_c = (m + M)a_{{\max}} = {fmt_frac(f_crit)}\text{{ N}}$。",
        explanation_en=rf"Pulling top block makes bottom plank passive: $a_{{\max}}=\frac{{\mu mg}}{{M}}={fmt_frac(a_max)}\text{{ m/s}}^2$, $F_c=(m+M)a_{{\max}}={fmt_frac(f_crit)}\text{{ N}}$.",
        steps_zh=(
            rf"第1步（定被动体）：隔离下方木板 $M$，$f_{{\max}} = \mu mg = {3 * m1}\text{{ N}}$。",
            rf"第2步（求最大共同加速度）：$a_{{\max}} = \frac{{{3 * m1}}}{{{m2}}} = {fmt_frac(a_max)}\text{{ m/s}}^2$。",
            rf"第3步（整体求临界力）：$F_c = ({m1} + {m2})a_{{\max}} = {fmt_frac(f_crit)}\text{{ N}}$。",
        ),
    )


def _hp_u03_t10_s4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        mu1 = rng.choice(["0.2", "0.4", "0.5"])
        mu2 = "0.2"
        v_eq = rng.choice([4, 6])

        return kc_spec(
            stem_zh=rf"长木板 $M=2\text{{ kg}}$ 在粗糙水平地面上向右滑行。将 $m=1\text{{ kg}}$ 的小滑块以相同的水平速度 $v={v_eq}\text{{ m/s}}$ 轻放在板上。块板间静、动摩擦因数均为 $\mu_1={mu1}$，板地间动摩擦因数为 $\mu_2={mu2}$。忽略其他阻力，此后两者如何运动？",
            stem_en=rf"A block ($m=1\text{{ kg}}$) and plank ($M=2\text{{ kg}}$) reach common speed $v={v_eq}\text{{ m/s}}$ on a rough floor (block-plank $\mu_s=\mu_k={mu1}$, plank-floor $\mu_k={mu2}$). How do they decelerate after matching?",
            correct_zh="一起保持相对静止共同匀减速直至停止",
            correct_en="They slow to rest together without relative slipping",
            distractors_zh=[
                "滑块因惯性保持匀速，一直向前滑动",
                "因为 $\\mu_1 > \\mu_2$，滑块减得更快而木板减得更慢，发生分减",
                "地面有摩擦故共速瞬间两者立即静止",
            ],
            distractors_en=[
                "Block keeps sliding forward at constant speed",
                "They separate with different decelerations because $\\mu_1 > \\mu_2$",
                "Both stop instantaneously at matching",
            ],
            misc_codes=(
                "hp_inertia_vel_depend_err",
                "hp_static_vs_kinetic_fric",
                "hp_brake_stop_overshoot",
            ),
            explanation_zh=rf"判断粗糙地面双面摩擦板块共速后“同减还是分减”：假设同减则共同减速度大小 $a = \mu_2 g$，此时所需板块间静摩擦为 $m\mu_2 g$；因 $\mu_1 = {mu1} \ge \mu_2 = {mu2}$，最大静摩擦足够提供所需向后加速度，故两者不分离、共同以 $a = \mu_2 g$ 减速。",
            explanation_en=rf"Since $\mu_1={mu1} \ge \mu_2={mu2}$, static friction supplies $m\mu_2 g$ so both decelerate together at $a=\mu_2 g$.",
            steps_zh=(
                r"第1步（假设同减）：整体列式得 $a_{\text{同}} = \mu_2 g$。",
                "为了得到这个加速度，滑块需要的摩擦力能否由两接触面之间的静摩擦提供？",
                r"第3步（判别 $\mu_1 \ge \mu_2$）：静摩擦够用，一起以 $\mu_2 g$ 同减。",
            ),
        )
    v_eq = rng.choice([3, 4, 5, 6])
    return kc_spec(
        stem_zh=rf"质量为 $m$ 的滑块与质量为 $M = 2m$ 的长木板在粗糙水平地面上达到共同速度 $v = {v_eq}\text{{ m/s}}$ 向右运动，忽略其他阻力，已知块板间静、动摩擦因数均为 $\mu_1 = 0.1$，板地间动摩擦因数为 $\mu_2 = 0.3$（即 $\mu_1 < \mu_2$，$g = 10\text{{ m/s}}^2$）。共速后紧接着两者如何运动，滑块加速度大小是多少：",
        stem_en=rf"Block $m$ and plank $M=2m$ match speed at $v={v_eq}\text{{ m/s}}$ on a rough floor (block-plank $\mu_s=\mu_k=0.1$, floor $\mu_k=0.3$, $g=10\text{{ m/s}}^2$). After matching, block deceleration and branch:",
        correct_zh=r"发生“分减”，滑块以 $a_1 = \mu_1 g = 1\text{ m/s}^2$ 减速，木板减速更快",
        correct_en=r"Separate deceleration: block decelerates at $a_1 = \mu_1 g = 1\text{ m/s}^2$ while plank slows faster",
        distractors_zh=[
            r"共同减速，滑块减速度大小为 $3\text{ m/s}^2$",
            r"滑块不受板的摩擦力，保持原速度匀速运动",
            r"两者均匀减速但滑块更快停下，木板减速度大小为 $\mu_2 g = 3\text{ m/s}^2$",
        ],
        distractors_en=[
            "Joint deceleration together at $3\\text{ m/s}^2$",
            "No friction on the block, so it moves at constant velocity",
            "The block slows faster than the plank, which decelerates at $\\mu_2 g = 3\\text{ m/s}^2$",
        ],
        misc_codes=(
            "hp_plank_block_rel_slip_crit",
            "hp_fbd_missing_force",
            "hp_static_vs_kinetic_fric",
        ),
        explanation_zh=r"因为 $\mu_1 = 0.1 < \mu_2 = 0.3$，滑块最大减速度仅 $\mu_1 g = 1\text{ m/s}^2$，跟不上木板随地面摩擦的大减速，故共速后立即“分减”：滑块相对木板向前滑，滑块 $a_1 = 1\text{ m/s}^2$，木板受地面向后摩擦与滑块向前摩擦共同作用，向左加速度大小 $(0.3\times3mg-0.1mg)/(2m)=4\,\mathrm{m/s^2}$。",
        explanation_en=r"Because $\mu_1 < \mu_2$, the block's max deceleration $\mu_1 g = 1\text{ m/s}^2$ cannot match the plank's, forcing separate deceleration.",
        steps_zh=(
            "先假设块、板共同减速。地面对木板的摩擦力由多大的支持力决定？",
            "比较滑块跟着木板减速所需的摩擦力与静摩擦上限。若不能共同减速，分别对块和板列式。",
            r"因为 $\mu_1 = 0.1 < \mu_2 = 0.3$，滑块最大减速度仅 $\mu_1 g = 1\text{ m/s}^2$，跟不上木板随地面摩擦的大减速，故共速后立即“分减”：滑块相对木板向前滑，滑块 $a_1 = 1\text{ m/s}^2$，木板受地面向后摩擦与滑块向前摩擦共同作用，向左加速度大小 $(0.3\times3mg-0.1mg)/(2m)=4\,\mathrm{m/s^2}$。",
        ),
    )


def _hp_u04_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    v0 = rng.choice([10, 15, 20])
    if unseen:
        # Vertical height h -> t = sqrt(2h/g), range x = v0 * t
        t = rng.choice([2, 3])
        h = 5 * t * t
        x_range = v0 * t
        return kc_spec(
            stem_zh=rf"从距水平地面高 $h = {h}\text{{ m}}$ 处以初速度 $v_0 = {v0}\text{{ m/s}}$ 水平抛出一小球（忽略空气阻力，$g = 10\text{{ m/s}}^2$），用正交分解法求小球的飞行时间与水平射程：",
            stem_en=rf"A ball is launched horizontally at $v_0={v0}\text{{ m/s}}$ from height $h={h}\text{{ m}}$ (no air drag, $g=10\text{{ m/s}}^2$). Time of flight and horizontal range:",
            correct_zh=rf"飞行时间 ${t}\text{{ s}}$，水平射程 ${x_range}\text{{ m}}$",
            correct_en=rf"Time ${t}\text{{ s}}$, range ${x_range}\text{{ m}}$",
            distractors_zh=[
                rf"飞行时间 ${t}\text{{ s}}$，水平射程 $\sqrt{{{x_range * x_range + h * h}}}\text{{ m}}$",
                rf"飞行时间 ${t / 2:g}\text{{ s}}$，水平射程 ${x_range / 2:g}\text{{ m}}$",
                rf"飞行时间 ${2 * t}\text{{ s}}$，水平射程 ${2 * x_range}\text{{ m}}$",
            ],
            distractors_en=[
                rf"Time ${t}\text{{ s}}$, range $\sqrt{{{x_range * x_range + h * h}}}\text{{ m}}$",
                rf"Time ${t / 2:g}\text{{ s}}$, range ${x_range / 2:g}\text{{ m}}$",
                rf"Time ${2 * t}\text{{ s}}$, range ${2 * x_range}\text{{ m}}$",
            ],
            misc_codes=(
                "hp_disp_vs_dist_scalar_err",
                "hp_kinematics_avg_v_err",
                "hp_projectile_vx_vy_mix",
            ),
            explanation_zh=rf"平抛正交分解：竖直自由落体 $h = \frac{{1}}{{2}}gt^2 \implies t = \sqrt{{\frac{{2\times {h}}}{{10}}}} = {t}\text{{ s}}$；水平匀速直线 $x = v_0 t = {v0}\times {t} = {x_range}\text{{ m}}$。",
            explanation_en=rf"Vertical $h=\frac{{1}}{{2}}gt^2 \implies t={t}\text{{ s}}$; horizontal $x=v_0 t={x_range}\text{{ m}}$.",
            steps_zh=(
                "把运动分成水平和竖直两部分。哪一方向上的位移直接由抛出高度给出？",
                "用这一方向的初速度、加速度和位移求时间。再用相同的时间求水平方向的位移。",
                rf"平抛正交分解：竖直自由落体 $h = \frac{{1}}{{2}}gt^2 \implies t = \sqrt{{\frac{{2\times {h}}}{{10}}}} = {t}\text{{ s}}$；水平匀速直线 $x = v_0 t = {v0}\times {t} = {x_range}\text{{ m}}$。",
            ),
        )
    t_p = rng.choice([1, 1.5, 2])
    vy_p = int(10 * t_p)
    scale = math.gcd(v0, vy_p)
    radicand = (v0 // scale) ** 2 + (vy_p // scale) ** 2
    root = math.isqrt(radicand)
    spd_s = str(scale * root) if root**2 == radicand else rf"{scale}\sqrt{{{radicand}}}"
    return kc_spec(
        stem_zh=rf"以水平初速度 $v_0 = {v0}\text{{ m/s}}$ 抛出一物块做平抛运动，取竖直向下为正，忽略阻力（$g = 10\text{{ m/s}}^2$），经过 $t = {t_p}\text{{ s}}$ 后（尚未落地），由正交计算求此时物块的竖直分速度 $v_y$ 与瞬时合速度大小 $v$：",
        stem_en=rf"A projectile is launched horizontally at $v_0={v0}\text{{ m/s}}$ ($g=10\text{{ m/s}}^2$). With downward positive and no drag, before landing after $t={t_p}\text{{ s}}$, find vertical $v_y$ and total speed $v$:",
        correct_zh=rf"$v_y = {vy_p:g}\text{{ m/s}}$，$v = {spd_s}\text{{ m/s}}$",
        correct_en=rf"$v_y = {vy_p:g}\text{{ m/s}}$, $v = {spd_s}\text{{ m/s}}$",
        distractors_zh=[
            rf"$v_y = {vy_p:g}\text{{ m/s}}$，$v = {v0 + vy_p:g}\text{{ m/s}}$",
            rf"$v_y = {vy_p:g}\text{{ m/s}}$，$v = {vy_p:g}\text{{ m/s}}$",
            rf"$v_y = -{vy_p}\text{{ m/s}}$，$v = {spd_s}\text{{ m/s}}$",
        ],
        distractors_en=[
            rf"$v_y = {vy_p:g}\text{{ m/s}}$, $v = {v0 + vy_p:g}\text{{ m/s}}$",
            rf"$v_y = {vy_p:g}\text{{ m/s}}$, $v = {vy_p:g}\text{{ m/s}}$",
            rf"$v_y = -{vy_p}\text{{ m/s}}$, $v = {spd_s}\text{{ m/s}}$",
        ],
        misc_codes=(
            "hp_force_parallelogram_err",
            "hp_projectile_vx_vy_mix",
            "hp_vector_sign_unassigned",
        ),
        explanation_zh=rf"平抛水平分速度恒为 $v_x = v_0 = {v0}\text{{ m/s}}$，竖直分速度 $v_y = gt = {vy_p:g}\text{{ m/s}}$；按勾股定理合成得合速度 $v = \sqrt{{v_x^2 + v_y^2}} = {spd_s}\text{{ m/s}}$。",
        explanation_en=rf"$v_x = v_0 = {v0}\text{{ m/s}}$, $v_y = gt = {vy_p:g}\text{{ m/s}}$, total speed $v = \sqrt{{v_x^2 + v_y^2}} = {spd_s}\text{{ m/s}}$.",
        steps_zh=(
            "画出速度的两个正交分量，标出平抛开始时各自的初值。",
            "判断每个分量随时间怎样变化。求合速度大小时，能否直接把两分量的大小相加？",
            rf"平抛水平分速度恒为 $v_x = v_0 = {v0}\text{{ m/s}}$，竖直分速度 $v_y = gt = {vy_p:g}\text{{ m/s}}$；按勾股定理合成得合速度 $v = \sqrt{{v_x^2 + v_y^2}} = {spd_s}\text{{ m/s}}$。",
        ),
    )


def _hp_u04_t05_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    r_m = rng.choice([2, 3])
    if unseen:
        return kc_spec(
            stem_zh=rf"质量为 $m$ 的小球在光滑水平桌面上用水平轻细线拴住绕固定钉子做半径为 $r = {r_m}\text{{ m}}$ 的匀速圆周运动，进行受力分析时，下列关于“向心力”的说法正确的是：",
            stem_en=rf"A ball ($m$) tied to a horizontal massless string performs uniform circular motion ($r={r_m}\text{{ m}}$) on a frictionless table. Which statement about centripetal force is right?",
            correct_zh="只有重力、支持力和线的拉力，线的拉力提供向心力",
            correct_en="Only weight, normal force and tension act. Tension supplies the centripetal force",
            distractors_zh=[
                "小球受重力、支持力、细线拉力和向心力共四个性质力",
                "小球在高速圆周运动时会额外产生一个向外的“离心力”来平衡拉力",
                "向心力与物体速度方向相同，始终维持速率不变",
            ],
            distractors_en=[
                "Four forces act including a separate centripetal force",
                "An outward centrifugal force balances tension",
                "Centripetal force is parallel to velocity",
            ],
            misc_codes=(
                "hp_centripetal_extra_force",
                "hp_fbd_missing_force",
                "hp_accel_dir_vel_dir_mix",
            ),
            explanation_zh="向心力是按效果命名的力，它是物体所受全部实际性质力的合力（或沿半径指向圆心的分力之和），绝不能在受力图上把向心力当作独立于重力/弹力/摩擦力之外的额外力多画一次。",
            explanation_en="Centripetal force is a net-force role fulfilled by real forces (tension here), never an extra real force in a free-body diagram.",
            steps_zh=(
                "先找出与小球发生相互作用的物体，逐一画出施加在小球上的力。",
                "竖直方向上的加速度是多少？再检查水平方向上有哪些力能改变小球的速度方向。",
                "小球受重力、桌面支持力和细线拉力。前两者平衡，拉力提供向心力，受力图中不能再另加一个向心力。",
            ),
        )
    return kc_spec(
        stem_zh=rf"在地面惯性系分析圆周运动时（如汽车以半径 $r = {r_m * 10}\text{{ m}}$ 水平转弯或圆锥摆转动），关于向心力本质的正确认知是：",
        stem_en=rf"In an inertial frame for circular motion (turn radius $r={r_m * 10}\text{{ m}}$ or conical pendulum), what is the true physical nature of centripetal force?",
        correct_zh="向心力是实际作用力沿半径指向圆心的合力",
        correct_en="Centripetal force is the inward radial resultant of the actual forces",
        distractors_zh=[
            "物体做圆周运动时自身会额外生出一种名为向心力的基本性质力",
            "匀速圆周运动的物体所受合外力为零，因为速率不变",
            "向心力方向恒定不变，因此匀速圆周运动是匀变速运动",
        ],
        distractors_en=[
            "An extra fundamental force arises during circular motion",
            "Net force is zero because speed is constant",
            "Centripetal force has constant direction",
        ],
        misc_codes=(
            "hp_centripetal_extra_force",
            "hp_accel_dir_vel_dir_mix",
            "hp_vector_sign_unassigned",
        ),
        explanation_zh="向心力指合外力沿半径指向圆心的分量。匀速圆周运动时切向分量为零，合外力全部提供向心力。变速圆周运动还要考虑切向分量。受力图只画实际作用力。",
        explanation_en="Centripetal force is the net radial force from real interactions; its direction changes continuously.",
        steps_zh=(
            "先以转弯的汽车为例，逐个指出施力物体。",
            "把实际受力的合力沿半径和切线分解。哪个分量改变速度方向？能不能再找到一个独立的施力物体？",
            "向心力指合外力沿半径指向圆心的分量。匀速圆周运动时切向分量为零，合外力全部提供向心力。变速圆周运动还要考虑切向分量。受力图只画实际作用力。",
        ),
    )


def _hp_u04_t10_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    r_ratio = rng.choice([4, 9])
    sqrt_r = int(math.isqrt(r_ratio))
    if unseen:
        # Compare kinetic energy / angular velocity / period between low orbit A and high orbit B (r_B = r_ratio * r_A)
        t_ratio = r_ratio * sqrt_r
        return kc_spec(
            stem_zh=rf"两颗质量相同的人造卫星绕地球做稳定圆轨道运动，轨道半径 $r_B = {r_ratio} r_A$，根据开普勒第三定律与万有引力充当向心力规律，两卫星周期之比 $T_A : T_B$ 与速率之比 $v_A : v_B$ 为：",
            stem_en=rf"Two satellites of equal mass follow circular orbits around Earth with $r_B = {r_ratio} r_A$. Ratios of period $T_A:T_B$ and orbital speed $v_A:v_B$:",
            correct_zh=rf"$T_A : T_B = 1 : {t_ratio}$，$v_A : v_B = {sqrt_r} : 1$",
            correct_en=rf"$T_A:T_B = 1:{t_ratio}$, $v_A:v_B = {sqrt_r}:1$",
            distractors_zh=[
                rf"$T_A : T_B = {t_ratio} : 1$，$v_A : v_B = 1 : {sqrt_r}$",
                rf"$T_A : T_B = 1 : {r_ratio}$，$v_A : v_B = {r_ratio} : 1$",
                rf"$T_A : T_B = 1 : {sqrt_r}$，$v_A : v_B = 1 : {sqrt_r}$",
            ],
            distractors_en=[
                rf"$T_A:T_B={t_ratio}:1$, $v_A:v_B=1:{sqrt_r}$",
                rf"$T_A:T_B=1:{r_ratio}$, $v_A:v_B={r_ratio}:1$",
                rf"$T_A:T_B=1:{sqrt_r}$, $v_A:v_B=1:{sqrt_r}$",
            ],
            misc_codes=(
                "hp_orbit_r_v_energy_err",
                "formula_misapplied",
                "hp_gear_belt_v_omega_mix",
            ),
            explanation_zh=rf"万有引力提供向心力：$v = \sqrt{{\frac{{GM}}{{r}}}} \propto r^{{-1/2}} \implies v_A:v_B = {sqrt_r}:1$；$T = 2\pi\sqrt{{\frac{{r^3}}{{GM}}}} \propto r^{{3/2}} \implies T_A:T_B = 1:{t_ratio}$，牢记“高轨低速大周期”。",
            explanation_en=rf"$v \propto r^{{-1/2}}$ gives ${sqrt_r}:1$, and $T \propto r^{{3/2}}$ gives $1:{t_ratio}$ (higher orbit = slower speed, longer period).",
            steps_zh=(
                "取同一中心天体，分别列出两颗卫星做圆周运动的径向方程。",
                "将两式相除，先比较速率。再用各自的轨道周长和速率比较周期，核对比值的顺序。",
                rf"万有引力提供向心力：$v = \sqrt{{\frac{{GM}}{{r}}}} \propto r^{{-1/2}} \implies v_A:v_B = {sqrt_r}:1$；$T = 2\pi\sqrt{{\frac{{r^3}}{{GM}}}} \propto r^{{3/2}} \implies T_A:T_B = 1:{t_ratio}$，牢记“高轨低速大周期”。",
            ),
        )
    alt_str = rng.choice(["地球", "月球"])
    return kc_spec(
        stem_zh=rf"在只考虑{alt_str}引力的理想模型中，比较同一颗卫星在低、高两条稳定圆轨道上的运动（高轨道半径为低轨道的 ${r_ratio}$ 倍），关于其稳定圆轨道线速度 $v$、角速度 $\omega$、周期 $T$ 及向心加速度 $a$ 的变化规律，完全正确的是：",
        stem_en=rf"For a satellite orbiting the {'Earth' if alt_str == '地球' else 'Moon'} under gravity alone, comparing a higher stable circular orbit (radius ${r_ratio}\times$) to a lower orbit, how do $v, \omega, T, a$ change?",
        correct_zh="$v$、$\\omega$ 和 $a$ 都减小，$T$ 增大",
        correct_en="Higher orbit has smaller $v, \\omega, a$ and larger period $T$",
        distractors_zh=[
            "$v$ 和 $a$ 增大，$\\omega$ 与 $T$ 均不变",
            "$v$ 与 $\\omega$ 减小，$T$ 与 $a$ 增大",
            "$v$ 和 $a$ 减小，$\\omega$ 增大，$T$ 减小",
        ],
        distractors_en=[
            "$v$ and $a$ increase, $\\omega$ and $T$ are unchanged",
            "$v$ and $\\omega$ decrease, $T$ and $a$ increase",
            "$v$ and $a$ decrease, $\\omega$ increases, $T$ decreases",
        ],
        misc_codes=("hp_gear_belt_v_omega_mix", "hp_orbit_r_v_energy_err", "formula_misapplied"),
        explanation_zh=r"由 $\frac{GMm}{r^2} = m\frac{v^2}{r} = m\omega^2 r = m\left(\frac{2\pi}{T}\right)^2 r = ma$ 得：$v \propto r^{-1/2}$、$\omega \propto r^{-3/2}$、$a \propto r^{-2}$ 随 $r$ 增大全减小，只有 $T \propto r^{3/2}$ 增大（高轨低速大周期）。",
        explanation_en=r"$v \propto r^{-1/2}$, $\omega \propto r^{-3/2}$, $a \propto r^{-2}$ all decrease with $r$, while $T \propto r^{3/2}$ increases.",
        steps_zh=(
            "比较的是两条稳定圆轨道。先用引力写出径向加速度。",
            "用线速度、角速度和周期分别表示径向加速度。把这三个量写成轨道半径的函数。",
            r"由 $\frac{GMm}{r^2} = m\frac{v^2}{r} = m\omega^2 r = m\left(\frac{2\pi}{T}\right)^2 r = ma$ 得：$v \propto r^{-1/2}$、$\omega \propto r^{-3/2}$、$a \propto r^{-2}$ 随 $r$ 增大全减小，只有 $T \propto r^{3/2}$ 增大（高轨低速大周期）。",
        ),
    )


def _hp_u05_t01_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    f_val = rng.choice([10, 20])
    s_val = rng.choice([4, 5])
    if unseen:
        # Friction on block moving forward by s_val: W_f = -f * s_val (cos 180 = -1)
        f_fric = rng.choice([3, 5])
        w_f = -f_fric * s_val
        w_pull = f_val * s_val
        w_tot = w_pull + w_f
        return kc_spec(
            stem_zh=rf"水平恒力 $F = {f_val}\text{{ N}}$ 向前拉木箱，木箱沿水平面向前移动的距离为 $s = {s_val}\text{{ m}}$，除拉力外仅滑动摩擦力做功，其大小为 $f = {f_fric}\text{{ N}}$。利用 $W = Fs\cos\theta$ 求摩擦力做的功 $W_f$ 与合外力总功 $W_{{\text{{总}}}}$：",
            stem_en=rf"Horizontal force $F={f_val}\text{{ N}}$ pulls a crate forward by $s={s_val}\text{{ m}}$ with only the pull and constant friction doing work. The friction magnitude is $f={f_fric}\text{{ N}}$. Friction work $W_f$ and net work $W_{{\text{{tot}}}}$:",
            correct_zh=rf"$W_f = {w_f}\text{{ J}}$，$W_{{\text{{总}}}} = {w_tot}\text{{ J}}$",
            correct_en=rf"$W_f = {w_f}\text{{ J}}$, $W_{{\text{{tot}}}} = {w_tot}\text{{ J}}$",
            distractors_zh=[
                rf"$W_f = +{f_fric * s_val}\text{{ J}}$，$W_{{\text{{总}}}} = {w_pull + f_fric * s_val}\text{{ J}}$",
                rf"$W_f = {w_f}\text{{ J}}$，$W_{{\text{{总}}}} = {w_pull}\text{{ J}}$",
                rf"$W_f = 0\text{{ J}}$，$W_{{\text{{总}}}} = {w_pull}\text{{ J}}$",
            ],
            distractors_en=[
                rf"$W_f = +{f_fric * s_val}\text{{ J}}$, $W_{{\text{{tot}}}} = {w_pull + f_fric * s_val}\text{{ J}}$",
                rf"$W_f = {w_f}\text{{ J}}$, $W_{{\text{{tot}}}} = {w_pull}\text{{ J}}$",
                rf"$W_f = 0\text{{ J}}$, $W_{{\text{{tot}}}} = {w_pull}\text{{ J}}$",
            ],
            misc_codes=(
                "hp_work_angle_cos_omitted",
                "hp_kinetic_thm_frame_err",
                "hp_fbd_missing_force",
            ),
            explanation_zh=rf"功是标量但有正负：摩擦力与位移方向夹角 $180^\circ$，$\cos 180^\circ = -1 \implies W_f = -{f_fric}\times {s_val} = {w_f}\text{{ J}}$；总功等于各力做功的代数和 $W_F + W_f = {w_pull} + ({w_f}) = {w_tot}\text{{ J}}$。",
            explanation_en=rf"Friction makes $180^\circ$ with displacement ($\cos 180^\circ=-1$), giving $W_f={w_f}\text{{ J}}$ and $W_{{\text{{tot}}}}={w_tot}\text{{ J}}$.",
            steps_zh=(
                "把位移、拉力和滑动摩擦力的方向标在同一幅图上。",
                "分别写出两力与位移之间的夹角。计算总功时，怎样处理各项的符号？",
                rf"功是标量但有正负：摩擦力与位移方向夹角 $180^\circ$，$\cos 180^\circ = -1 \implies W_f = -{f_fric}\times {s_val} = {w_f}\text{{ J}}$；总功等于各力做功的代数和 $W_F + W_f = {w_pull} + ({w_f}) = {w_tot}\text{{ J}}$。",
            ),
        )
    # Force F at 37 deg (cos 37 = 0.8) or 60 deg (cos 60 = 0.5) above horizontal
    theta_d, cos_f, w_ans_num = rng.choice(
        [(60, Fraction(1, 2), f_val * s_val // 2), (37, Fraction(4, 5), f_val * s_val * 4 // 5)]
    )
    return kc_spec(
        stem_zh=rf"恒力 $F = {f_val}\text{{ N}}$ 与水平位移方向成 $\theta = {theta_d}^\circ$ 角斜向上拉滑块在光滑水平面上移动距离 $s = {s_val}\text{{ m}}$（若 $\theta=37^\circ$ 取 $\cos 37^\circ = 0.8$），滑块始终不离开平面。合外力的总功是多少：",
        stem_en=rf"Constant force $F={f_val}\text{{ N}}$ at $\theta={theta_d}^\circ$ above the horizontal moves a block horizontally by $s={s_val}\text{{ m}}$ on a smooth floor. Take $\cos 37^\circ=0.8$ if needed. Assuming contact is maintained, find the net work:",
        correct_zh=rf"${w_ans_num}\text{{ J}}$",
        correct_en=rf"${w_ans_num}\text{{ J}}$",
        distractors_zh=[
            rf"${f_val * s_val}\text{{ J}}$",
            rf"${fmt_frac(Fraction(f_val * s_val * cos_f.numerator**2, cos_f.denominator**2))}\text{{ J}}$",
            rf"$-{w_ans_num}\text{{ J}}$",
        ],
        distractors_en=[
            rf"${f_val * s_val}\text{{ J}}$",
            rf"${fmt_frac(Fraction(f_val * s_val * cos_f.numerator**2, cos_f.denominator**2))}\text{{ J}}$",
            rf"$-{w_ans_num}\text{{ J}}$",
        ],
        misc_codes=("hp_work_angle_cos_omitted", "formula_misapplied", "sign_inversion"),
        explanation_zh=rf"恒力做功必须乘以力与位移夹角余弦：$W = Fs\cos {theta_d}^\circ = {f_val}\times {s_val}\times {fmt_frac(cos_f)} = {w_ans_num}\text{{ J}}$；重力与支持力垂直位移做功为零，故总功亦为 ${w_ans_num}\text{{ J}}$。",
        explanation_en=rf"$W = Fs\cos {theta_d}^\circ = {w_ans_num}\text{{ J}}$; normal and gravity are perpendicular to displacement (zero work).",
        steps_zh=(
            "先列出滑块所受的力，在图中标出各力与位移的夹角。",
            "把每个力投影到位移方向。哪些投影能影响合外力的功？",
            rf"恒力做功必须乘以力与位移夹角余弦：$W = Fs\cos {theta_d}^\circ = {f_val}\times {s_val}\times {fmt_frac(cos_f)} = {w_ans_num}\text{{ J}}$；重力与支持力垂直位移做功为零，故总功亦为 ${w_ans_num}\text{{ J}}$。",
        ),
    )


def _hp_u05_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    m = rng.choice([2, 4])
    if unseen:
        # Block slides up rough or smooth ramp OR falls from height h and enters sand depth d -> find average resistance force f!
        # Let's do: m slides horizontally at v0 = 6 m/s into rough patch and stops after s = 3 m (or v0=4, s=2) -> f*s = 1/2 m v0^2
        v0 = rng.choice([4, 6])
        s = 2 if v0 == 4 else 3
        f_res = (m * v0 * v0 // 2) // s
        return kc_spec(
            stem_zh=rf"质量 $m = {m}\text{{ kg}}$ 的物块以初速度 $v_0 = {v0}\text{{ m/s}}$ 冲上粗糙水平面滑行 $s = {s}\text{{ m}}$ 后停下，仅水平阻力做功。应用单过程动能定理求它受到的水平阻力对路程的平均值大小为：",
            stem_en=rf"A ${m}\text{{ kg}}$ block with $v_0={v0}\text{{ m/s}}$ slides $s={s}\text{{ m}}$ to a stop on a rough horizontal floor. Only friction does work. Magnitude of the distance-averaged friction force:",
            correct_zh=rf"${f_res}\text{{ N}}$",
            correct_en=rf"${f_res}\text{{ N}}$",
            distractors_zh=[
                rf"${f_res * 2}\text{{ N}}$",
                rf"${f_res // 2}\text{{ N}}$",
                rf"$-{f_res}\text{{ N}}$",
            ],
            distractors_en=[
                rf"${f_res * 2}\text{{ N}}$",
                rf"${f_res // 2}\text{{ N}}$",
                rf"$-{f_res}\text{{ N}}$",
            ],
            misc_codes=(
                "hp_dim_homogeneity_exp_err",
                "formula_misapplied",
                "hp_work_angle_cos_omitted",
            ),
            explanation_zh=rf"选地面为惯性系，对物块滑行全过程列单过程动能定理：$W_{{\text{{总}}}} = -fs = 0 - \frac{{1}}{{2}}mv_0^2 = -{m * v0 * v0 // 2}\text{{ J}}$，解得阻力大小 $f = {f_res}\text{{ N}}$。",
            explanation_en=rf"By work-energy theorem relative to ground: $-fs = 0 - \frac{{1}}{{2}}mv_0^2 \implies f = {f_res}\text{{ N}}$.",
            steps_zh=(
                r"第1步（定研究过程与惯性系）：以地面为参考系。",
                rf"第2步（列动能定理）：$-f\cdot {s} = 0 - \frac{{1}}{{2}}\times {m}\times {v0}^2$。",
                rf"第3步（求解大小）：$f = {f_res}\text{{ N}}$。",
            ),
        )
    v1 = rng.choice([2, 4])
    v2 = v1 + 4
    w_tot = m * (v2 * v2 - v1 * v1) // 2
    w_wrong = m * (v2 - v1) ** 2 // 2
    return kc_spec(
        stem_zh=rf"在地面惯性参考系下，质量 $m = {m}\text{{ kg}}$ 的小车视为质点，由初速度 $v_1 = {v1}\text{{ m/s}}$ 加速到末速度 $v_2 = {v2}\text{{ m/s}}$，利用单过程动能定理求合外力对小车所做的总功 $W_{{\text{{总}}}}$：",
        stem_en=rf"Relative to ground, a ${m}\text{{ kg}}$ cart treated as a point mass accelerates from $v_1={v1}\text{{ m/s}}$ to $v_2={v2}\text{{ m/s}}$. Net work $W_{{\text{{tot}}}}$ by work-energy theorem:",
        correct_zh=rf"${w_tot}\text{{ J}}$",
        correct_en=rf"${w_tot}\text{{ J}}$",
        distractors_zh=[
            rf"${w_wrong}\text{{ J}}$",
            rf"${2 * w_tot}\text{{ J}}$",
            rf"${m * (v2 * v2) // 2}\text{{ J}}$",
        ],
        distractors_en=[
            rf"${w_wrong}\text{{ J}}$",
            rf"${2 * w_tot}\text{{ J}}$",
            rf"${m * (v2 * v2) // 2}\text{{ J}}$",
        ],
        misc_codes=("hp_kinetic_thm_frame_err", "formula_misapplied", "hp_fbd_missing_force"),
        explanation_zh=rf"动能定理中的位移和速度必须取同一惯性参考系（默认地面），且 $\Delta E_k = \frac{{1}}{{2}}mv_2^2 - \frac{{1}}{{2}}mv_1^2 \neq \frac{{1}}{{2}}m(v_2-v_1)^2$，故 $W_{{\text{{总}}}} = \frac{{1}}{{2}}\times {m}({v2}^2 - {v1}^2) = {w_tot}\text{{ J}}$。",
        explanation_en=rf"$W_{{\text{{tot}}}} = \frac{{1}}{{2}}m(v_2^2 - v_1^2) = {w_tot}\text{{ J}}$.",
        steps_zh=(
            r"第1步（确认同一惯性系）：初末速度与位移均对地面测量。",
            rf"第2步（代入动能增量）：$\frac{{1}}{{2}}\times {m}\times ({v2}^2 - {v1}^2)$。",
            rf"第3步（求总功）：${w_tot}\text{{ J}}$。",
        ),
    )


def _hp_u05_t05_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    h = rng.choice([5, 10])
    if unseen:
        return kc_spec(
            stem_zh=rf"质量为 2 kg 的滑块视为质点，沿光滑固定的内凹圆弧轨道从距底端竖直高度 $h = {h}\text{{ m}}$ 处无初速滑下至底端（只有重力和支持力，取 g 为 10 m/s²），比较支持力的功、动能增量和机械能，下列判断正确的是：",
            stem_en=rf"A 2 kg particle starts from rest on a fixed smooth curved track and descends through a vertical height $h={h}\text{{ m}}$ under gravity and the normal force only. Take g = 10 m/s². Compare normal work, kinetic energy gain, and mechanical energy:",
            correct_zh=rf"支持力不做功，动能增加 {20 * h} J，机械能守恒",
            correct_en=rf"Normal work is zero, kinetic energy increases by {20 * h} J and mechanical energy is conserved",
            distractors_zh=[
                rf"支持力不做功，动能增加 {20 * h} J，机械能也增加 {20 * h} J",
                rf"支持力做功 −{20 * h} J，动能不变，机械能减少 {20 * h} J",
                rf"支持力做正功，动能增加 {40 * h} J，机械能仍然守恒",
            ],
            distractors_en=[
                rf"Normal work is zero and kinetic and mechanical energies both increase by {20 * h} J",
                rf"Normal work is −{20 * h} J, kinetic energy is unchanged and mechanical energy decreases by {20 * h} J",
                rf"Normal work is positive, kinetic energy increases by {40 * h} J and mechanical energy is conserved",
            ],
            misc_codes=(
                "hp_energy_conserv_noncons",
                "hp_work_angle_cos_omitted",
                "domain_boundary_omitted",
            ),
            explanation_zh="把重力势能计入机械能。固定光滑轨道的支持力垂直于切向速度，功率为零，因此动能的增加等于重力势能的减少。",
            explanation_en=rf"The normal is perpendicular to motion throughout. Gravity supplies the entire kinetic energy gain of {20 * h} J, equal to the decrease in gravitational potential energy.",
            steps_zh=(
                r"第1步（选系统）：计入滑块和地球的重力势能，检查其他力在任意一段的总功。",
                "在圆弧上任选一点，比较轨道支持力与该点切线的方向。再用高度差计算重力势能的变化。",
                f"支持力始终垂直于运动方向，不做功。重力势能减少，动能增加 $2\\times10\\times{h}={2 * 10 * h}\\text{{ J}}$，机械能守恒。",
            ),
        )
    return kc_spec(
        stem_zh=rf"在判断复杂多物体系统（如高 $h = {h}\text{{ m}}$ 处物体带弹簧下落或沿可动斜面滑下）机械能是否守恒时，计入重力势能和系统内的弹性势能。以下哪项条件足以保证所讨论系统的机械能守恒？",
        stem_en=rf"Consider a system such as a block falling ${h}\text{{ m}}$ with a spring attached or sliding on a movable wedge. Include gravitational and internal elastic potential energies. Which condition guarantees conservation of mechanical energy?",
        correct_zh="只有重力和系统内理想弹簧的弹力做功，系统内只有动能与相应势能相互转化",
        correct_en="Only gravity and internal ideal spring forces do work, converting kinetic and the corresponding potential energies into one another",
        distractors_zh=[
            "只要系统所受合外力为零，系统机械能就一定守恒",
            "水平传送带通过静摩擦带动物块，只要不打滑就能保证物块的机械能守恒",
            "光滑可动斜面开始后退时，滑块自身动能与重力势能的和也一定守恒",
        ],
        distractors_en=[
            "Zero net external force guarantees mechanical energy conservation",
            "A horizontal belt acts on a block through static friction. No slipping guarantees conservation of the block’s mechanical energy",
            "The sum of the block’s kinetic and gravitational potential energies is conserved even as a smooth wedge starts to recoil",
        ],
        misc_codes=(
            "hp_energy_conserv_noncons",
            "domain_boundary_omitted",
            "hp_kinetic_thm_frame_err",
        ),
        explanation_zh="在这里，重力和弹簧弹力做的功可用相应势能的减少量计算。其他力做功之和为零，机械能守恒。仅知合外力为零还不够，两物体相对滑动生热就能使系统机械能减少。即使没有滑动，运动的传送带也能通过静摩擦给物块传递能量。",
        explanation_en="The kinetic energy gained equals the potential energy lost when other forces do no net work. Internal sliding can dissipate energy even with zero net external force. Without slipping, static friction from an accelerating belt can still transfer energy to the block.",
        steps_zh=(
            "先划定系统，写出题中计入机械能的各项。",
            "想象两个物块在光滑地面上相互摩擦生热。合外力和机械能的变化能否由同一个条件判断？",
            "在这里，重力和弹簧弹力做的功可用相应势能的减少量计算。其他力做功之和为零，机械能守恒。仅知合外力为零还不够，两物体相对滑动生热就能使系统机械能减少。即使没有滑动，运动的传送带也能通过静摩擦给物块传递能量。",
        ),
    )


def _hp_u06_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    k_q = rng.choice([2, 4])
    if unseen:
        # Equal positive charges +Q at (-a, 0) and (+a, 0): midpoint field E = 0!
        # Opposite charges +Q and -Q: midpoint E = 2 * kQ/a^2 pointing from +Q to -Q!
        e_single = k_q * 9
        return kc_spec(
            stem_zh=rf"真空中 $x$ 轴上两点固定等量异种点电荷 $+Q$ 和 $-Q$，已知单电荷 $+Q$ 在两点连线中点 $P$ 处产生的电场强度大小为 $E_0 = {e_single}\text{{ N/C}}$。根据点电荷场强叠加原理，中点 $P$ 处的合场强大小与方向为：",
            stem_en=rf"Equal opposite charges $+Q$ and $-Q$ sit on the $x$-axis. Each creates field magnitude $E_0={e_single}\text{{ N/C}}$ at midpoint $P$. Net field at $P$:",
            correct_zh=rf"大小 ${2 * e_single}\text{{ N/C}}$，方向由 $+Q$ 指向 $-Q$",
            correct_en=rf"${2 * e_single}\text{{ N/C}}$ from $+Q$ toward $-Q$",
            distractors_zh=[
                r"$0\text{ N/C}$",
                rf"大小 ${e_single}\text{{ N/C}}$，方向由 $-Q$ 指向 $+Q$",
                rf"大小 ${2 * e_single}\text{{ N/C}}$，方向由 $-Q$ 指向 $+Q$",
            ],
            distractors_en=[
                "$0\\text{ N/C}$",
                rf"${e_single}\text{{ N/C}}$ from $-Q$ to $+Q$",
                rf"${2 * e_single}\text{{ N/C}}$ from $-Q$ to $+Q$",
            ],
            misc_codes=(
                "hp_force_parallelogram_err",
                "hp_vector_sign_unassigned",
                "hp_coulomb_field_dir_err",
            ),
            explanation_zh=rf"在中点，正电荷产生的场强背离 $+Q$，负电荷产生的场强指向 $-Q$。两矢量同向相加得 $E = E_0 + E_0 = {2 * e_single}\text{{ N/C}}$，方向指向 $-Q$。",
            explanation_en=rf"Both field vectors point from $+Q$ to $-Q$ at the midpoint, adding to ${2 * e_single}\text{{ N/C}}$.",
            steps_zh=(
                "在中点放一个正试探电荷，先只考虑其中一个场源对它的作用。",
                "再独立画出另一个场源在同一点产生的场强。比较两支箭头的方向和长度后进行矢量合成。",
                rf"在中点，正电荷产生的场强背离 $+Q$，负电荷产生的场强指向 $-Q$。两矢量同向相加得 $E = E_0 + E_0 = {2 * e_single}\text{{ N/C}}$，方向指向 $-Q$。",
            ),
        )
    # Orthogonal fields in a 3:4 ratio, with four distinct magnitudes.
    scale = k_q - rng.choice([0, 1])
    e_a, e_b, e_tot = 3 * scale, 4 * scale, 5 * scale
    return kc_spec(
        stem_zh=rf"真空中某点 $P$ 处同时存在两个点电荷产生的静电场：$Q_1$ 在 $P$ 处场强方向正东、大小 $E_1 = {e_a}\text{{ N/C}}$，$Q_2$ 在 $P$ 处场强方向正北、大小 $E_2 = {e_b}\text{{ N/C}}$。按场强叠加原理求 $P$ 处合场强大小：",
        stem_en=rf"At point $P$, charge $Q_1$ produces $E_1={e_a}\text{{ N/C}}$ east and $Q_2$ produces $E_2={e_b}\text{{ N/C}}$ north. Net field magnitude at $P$:",
        correct_zh=rf"${e_tot}\text{{ N/C}}$",
        correct_en=rf"${e_tot}\text{{ N/C}}$",
        distractors_zh=[
            rf"${e_a + e_b}\text{{ N/C}}$",
            rf"${abs(e_b - e_a)}\text{{ N/C}}$",
            rf"${e_b}\text{{ N/C}}$",
        ],
        distractors_en=[
            rf"${e_a + e_b}\text{{ N/C}}$",
            rf"${abs(e_b - e_a)}\text{{ N/C}}$",
            rf"${e_b}\text{{ N/C}}$",
        ],
        misc_codes=(
            "hp_force_parallelogram_err",
            "hp_vector_sign_unassigned",
            "hp_coulomb_field_dir_err",
        ),
        explanation_zh=rf"电场强度是矢量，正交两矢量按平行四边形（勾股）定则叠加：$E = \sqrt{{E_1^2 + E_2^2}} = \sqrt{{{e_a}^2 + {e_b}^2}} = {e_tot}\text{{ N/C}}$。",
        explanation_en=rf"Electric field is a vector: $E = \sqrt{{{e_a}^2 + {e_b}^2}} = {e_tot}\text{{ N/C}}$.",
        steps_zh=(
            r"第1步（定矢量性）：不可将正交两场强直接代数相加。",
            rf"第2步（正交矢量合成）：$E = \sqrt{{{e_a}^2 + {e_b}^2}}$。",
            rf"第3步（求值）：$E = {e_tot}\text{{ N/C}}$。",
        ),
    )


def _hp_u06_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    q_u = rng.choice([2, 3])
    phi_a = rng.choice([10, 12])
    phi_b = -rng.choice([2, 4])
    if unseen:
        # Negative charge q = -q_u microcoulombs moved from B (phi_b) to A (phi_a):
        # W_BA = q * (phi_b - phi_a) = (-q_u)*(phi_b - phi_a) = q_u*(phi_a - phi_b) > 0!
        u_ba = phi_b - phi_a
        w_ba = (-q_u) * u_ba
        return kc_spec(
            stem_zh=rf"在静电场中，将带负电的点电荷 $q = -{q_u}\times 10^{{-6}}\text{{ C}}$ 从电势 $\varphi_B = {phi_b}\text{{ V}}$ 的 $B$ 点移到电势 $\varphi_A = {phi_a}\text{{ V}}$ 的 $A$ 点，忽略它对原场的影响，电场力所做的功为：",
            stem_en=rf"In a fixed external electrostatic field move negative charge $q=-{q_u}\times 10^{{-6}}\text{{ C}}$ from $\varphi_B={phi_b}\text{{ V}}$ to $\varphi_A={phi_a}\text{{ V}}$. Electric work $W_{{BA}}$:",
            correct_zh=rf"$+{w_ba}\times 10^{{-6}}\text{{ J}}$",
            correct_en=rf"$+{w_ba}\times 10^{{-6}}\text{{ J}}$",
            distractors_zh=[
                rf"$-{w_ba}\times 10^{{-6}}\text{{ J}}$",
                rf"$+{q_u * (phi_a + phi_b)}\times 10^{{-6}}\text{{ J}}$",
                rf"$-{q_u * (phi_a + phi_b)}\times 10^{{-6}}\text{{ J}}$",
            ],
            distractors_en=[
                rf"$-{w_ba}\times 10^{{-6}}\text{{ J}}$",
                rf"$+{q_u * (phi_a + phi_b)}\times 10^{{-6}}\text{{ J}}$",
                rf"$-{q_u * (phi_a + phi_b)}\times 10^{{-6}}\text{{ J}}$",
            ],
            misc_codes=("hp_ep_neg_charge_phi_err", "sign_inversion", "formula_misapplied"),
            explanation_zh=rf"带符号代值：$U_{{BA}} = \varphi_B - \varphi_A = {phi_b} - {phi_a} = {u_ba}\text{{ V}}$，故 $W_{{BA}} = qU_{{BA}} = (-{q_u}\times 10^{{-6}})\times({u_ba}) = +{w_ba}\times 10^{{-6}}\text{{ J}}$（负电荷往高电势移动，电势能减小，电场力做正功）。",
            explanation_en=rf"$W_{{BA}} = q(\varphi_B-\varphi_A) = (-{q_u}\times 10^{{-6}})({u_ba}) = +{w_ba}\times 10^{{-6}}\text{{ J}}$.",
            steps_zh=(
                rf"第1步（算带符号电势差）：$U_{{BA}} = \varphi_B - \varphi_A = {u_ba}\text{{ V}}$。",
                rf"第2步（代入带符号电量 $q$）：$W_{{BA}} = (-{q_u}\times 10^{{-6}})\times({u_ba})$。",
                rf"第3步（判正负号）：得 $+{w_ba}\times 10^{{-6}}\text{{ J}}$。",
            ),
        )
    ep_a = (-q_u) * phi_a
    ep_b = (-q_u) * phi_b
    delta_ep = ep_b - ep_a
    return kc_spec(
        stem_zh=rf"已知给定静电场中 $A$ 点电势 $\varphi_A = {phi_a}\text{{ V}}$、$B$ 点电势 $\varphi_B = {phi_b}\text{{ V}}$，将负电荷 $q = -{q_u}\text{{ C}}$ 从 $A$ 点移至 $B$ 点，忽略电荷对原场的影响。已知 $E_p = q\varphi$ 与 $W_{{AB}} = -\Delta E_p$，则 $E_{{pA}}$ 及电场力做功 $W_{{AB}}$ 为：",
        stem_en=rf"In a fixed external electrostatic field with $\varphi_A={phi_a}\text{{ V}}$ and $\varphi_B={phi_b}\text{{ V}}$, for negative charge $q=-{q_u}\text{{ C}}$ moved $A\to B$, find $E_{{pA}}$ and $W_{{AB}}$:",
        correct_zh=rf"$E_{{pA}} = {ep_a}\text{{ J}}$，$W_{{AB}} = -{delta_ep}\text{{ J}}$",
        correct_en=rf"$E_{{pA}} = {ep_a}\text{{ J}}$, $W_{{AB}} = -{delta_ep}\text{{ J}}$",
        distractors_zh=[
            rf"$E_{{pA}} = {abs(ep_a)}\text{{ J}}$，$W_{{AB}} = +{delta_ep}\text{{ J}}$",
            rf"$E_{{pA}} = {ep_a}\text{{ J}}$，$W_{{AB}} = +{delta_ep}\text{{ J}}$",
            rf"$E_{{pA}} = {ep_b}\text{{ J}}$，$W_{{AB}} = -{delta_ep}\text{{ J}}$",
        ],
        distractors_en=[
            rf"$E_{{pA}} = {abs(ep_a)}\text{{ J}}$, $W_{{AB}} = +{delta_ep}\text{{ J}}$",
            rf"$E_{{pA}} = {ep_a}\text{{ J}}$, $W_{{AB}} = +{delta_ep}\text{{ J}}$",
            rf"$E_{{pA}} = {ep_b}\text{{ J}}$, $W_{{AB}} = -{delta_ep}\text{{ J}}$",
        ],
        misc_codes=("hp_ep_neg_charge_phi_err", "hp_work_angle_cos_omitted", "formula_misapplied"),
        explanation_zh=rf"计算电势能和电场力做功时一律代入电荷与电势正负号：$E_{{pA}} = q\varphi_A = (-{q_u})({phi_a}) = {ep_a}\text{{ J}}$，$E_{{pB}} = (-{q_u})({phi_b}) = +{ep_b}\text{{ J}}$；$\Delta E_p = E_{{pB}} - E_{{pA}} = {delta_ep}\text{{ J}}$，故 $W_{{AB}} = -\Delta E_p = -{delta_ep}\text{{ J}}$。",
        explanation_en=rf"$E_{{pA}} = {ep_a}\text{{ J}}$, $E_{{pB}} = {ep_b}\text{{ J}}$, and $W_{{AB}} = -(E_{{pB}}-E_{{pA}}) = -{delta_ep}\text{{ J}}$.",
        steps_zh=(
            "标出起点和终点。把电荷量连同符号分别乘以两点的电势。",
            "用末态减初态求电势能的变化量，检查电场力做功与这个变化量的符号关系。",
            rf"计算电势能和电场力做功时一律代入电荷与电势正负号：$E_{{pA}} = q\varphi_A = (-{q_u})({phi_a}) = {ep_a}\text{{ J}}$，$E_{{pB}} = (-{q_u})({phi_b}) = +{ep_b}\text{{ J}}$；$\Delta E_p = E_{{pB}} - E_{{pA}} = {delta_ep}\text{{ J}}$，故 $W_{{AB}} = -\Delta E_p = -{delta_ep}\text{{ J}}$。",
        ),
    )


def _hp_u06_t07_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    k_d = rng.choice([2, 3])
    if unseen:
        # Constant U (connected to battery): d increases by factor k_d -> C = eps S / (4 pi k d) decreases to C/k_d; Q=CU decreases; E = U/d decreases!
        return kc_spec(
            stem_zh=rf"平行板电容器始终与非零恒压直流电源相连，正对面积和介质不变，忽略边缘效应，若将两极板间距离 $d$ 缓慢增大到原来的 ${k_d}$ 倍，则电容 $C$、带电量 $Q$ 与板间场强 $E$ 的动态变化分别为：",
            stem_en=rf"A parallel-plate capacitor stays connected to a nonzero constant-voltage source (fixed area and dielectric, no fringing). Separating plates to ${k_d}d$ changes $C, Q, E$ as:",
            correct_zh="电容 $C$ 变小、电量 $Q$ 变小、场强 $E$ 变小",
            correct_en="$C$ decreases, $Q$ decreases, and $E$ decreases",
            distractors_zh=[
                "电容 $C$ 变小、电量 $Q$ 不变、场强 $E$ 不变",
                "电容 $C$ 变大、电量 $Q$ 变大、场强 $E$ 不变",
                "电容 $C$ 变小、电量 $Q$ 变小、场强 $E$ 不变",
            ],
            distractors_en=[
                "$C$ decreases while $Q$ and $E$ stay constant",
                "$C$ and $Q$ increase while $E$ stays constant",
                "$C$ and $Q$ decrease while $E$ stays constant",
            ],
            misc_codes=("hp_cap_const_q_vs_u", "formula_misapplied", "hp_efield_u_ed_proj_err"),
            explanation_zh="恒压源保持 $U$ 不变：由决定式 $C = \\frac{\\varepsilon_r S}{4\\pi k d}$ 知 $d$ 增大使 $C$ 减小；因 $U$ 不变故 $Q = CU$ 减小；场强 $E = \\frac{U}{d}$ 也随之减小。",
            explanation_en="Connected to battery means constant $U$: larger $d$ reduces $C$, $Q=CU$, and $E=U/d$.",
            steps_zh=(
                "极板间距改变时，恒压电源保证哪个量不变？",
                "先用平行板电容的决定式，再用 $Q=CU$ 和 $E=U/d$ 分别判断电荷量和场强的变化。",
                "电压不变，间距增大使电容和场强都变小。由 $Q=CU$ 可知极板带电量也变小。",
            ),
        )
    # Disconnected from battery (constant Q): d increases by k_d -> C decreases, U=Q/C increases, E = 4*pi*k*Q/(eps*S) INVARIANT!
    return kc_spec(
        stem_zh=rf"平行板电容器充电后与电源断开且不漏电，忽略边缘效应，现将两极板距离 $d$ 增大为原来的 ${k_d}$ 倍（正对面积与介质不变），则电容 $C$、电压 $U$ 与匀强场强 $E$ 的动态变化分别是：",
        stem_en=rf"A charged capacitor is disconnected from the battery (fixed area and dielectric, no leakage or fringing), and plate spacing $d$ increases to ${k_d}d$. How do $C, U, E$ change?",
        correct_zh="电容 $C$ 变小、电压 $U$ 变大、板间场强 $E$ 保持不变",
        correct_en="$C$ decreases, $U$ increases, and $E$ remains constant",
        distractors_zh=[
            "电容 $C$ 变小、电压 $U$ 不变、场强 $E$ 变小",
            "电容 $C$ 变小、电压 $U$ 变大、场强 $E$ 也随 $d$ 增大而变大",
            "电容 $C$ 不变、电压 $U$ 变大、场强 $E$ 变小",
        ],
        distractors_en=[
            "$C$ decreases, $U$ constant, $E$ decreases",
            "$C$ decreases, $U$ and $E$ both increase",
            "$C$ constant, $U$ increases, $E$ decreases",
        ],
        misc_codes=("hp_cap_const_q_vs_u", "hp_efield_u_ed_proj_err", "formula_misapplied"),
        explanation_zh="断开电源且无漏电，极板的自由电荷量 $Q$ 不变：由 $C = \\frac{\\varepsilon_r S}{4\\pi k d}$ 知 $d$ 增大使 $C$ 减小，于是 $U = \\frac{Q}{C}$ 增大；而 $E = \\frac{U}{d} = \\frac{4\\pi k Q}{\\varepsilon_r S}$ 与 $d$ 无关，故改变板距场强 $E$ 不变！",
        explanation_en="Disconnected from source keeps $Q$ fixed: $C$ drops, $U=Q/C$ rises, and $E=4\\pi k Q/(\\varepsilon_r S)$ stays independent of $d$.",
        steps_zh=(
            "断开电源后，极板的电荷有没有流出的通路？",
            "由极板间距判断电容的变化，再分别用 $Q=CU$ 和 $E=U/d$ 比较电压和场强。",
            "电荷量不变，电容与间距成反比，电压与间距成正比。因此电容变小，电压变大，板间场强不变。",
        ),
    )


def _hp_u07_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        main_mm = rng.choice([22, 34])
        idx_20 = rng.choice([7, 13])
        zero_mm = rng.choice([Fraction(-1, 10), Fraction(1, 10)])
        total_mm = main_mm + Fraction(idx_20, 20)
        cm_str = f"{float(total_mm - zero_mm) / 10:.3f}"
        uncorrected_cm = f"{float(total_mm) / 10:.3f}"
        no_zero_str = f"{float(total_mm):.2f}"
        return kc_spec(
            stem_zh=rf"用 20 分度游标卡尺（分度值 $0.05\text{{ mm}}$）测量一金属杆直径，主尺读数为 ${main_mm}\text{{ mm}}$，从游标零线起第 ${idx_20}$ 格末端与主尺刻线对齐，闭合量爪时的零误差为 ${float(zero_mm):+.2f}\text{{ mm}}$。修正后直径（换算为 $\text{{cm}}$）应记录为：",
            stem_en=rf"A 20-division vernier caliper ($0.05\text{{ mm}}$) reads main ${main_mm}\text{{ mm}}$ with vernier division ${idx_20}$ aligned. With zero error ${float(zero_mm):+.2f}\text{{ mm}}$ when closed, give the corrected diameter in $\text{{cm}}$:",
            correct_zh=rf"${cm_str}\text{{ cm}}$",
            correct_en=rf"${cm_str}\text{{ cm}}$",
            distractors_zh=[
                rf"${uncorrected_cm}\text{{ cm}}$",
                rf"${float(total_mm - zero_mm):.2f}\text{{ cm}}$",
                rf"${float(total_mm + zero_mm) / 10:.3f}\text{{ cm}}$",
            ],
            distractors_en=[
                rf"${uncorrected_cm}\text{{ cm}}$",
                rf"${float(total_mm - zero_mm):.2f}\text{{ cm}}$",
                rf"${float(total_mm + zero_mm) / 10:.3f}\text{{ cm}}$",
            ],
            misc_codes=("hp_vernier_est_read_err", "hp_si_base_unit_mix", "sign_inversion"),
            explanation_zh=rf"游标卡尺不另估读，示值为 $({main_mm}+{idx_20}\times 0.05)\,\mathrm{{mm}}={no_zero_str}\,\mathrm{{mm}}$。减去带符号的零误差，$[{no_zero_str}-({float(zero_mm):+.2f})]\,\mathrm{{mm}}={cm_str}\,\mathrm{{cm}}$。",
            explanation_en=rf"The indicated length is ${no_zero_str}\,\mathrm{{mm}}$, without an extra estimated digit. Subtract the signed zero error of ${float(zero_mm):+.2f}\,\mathrm{{mm}}$ and convert to ${cm_str}\,\mathrm{{cm}}$.",
            steps_zh=(
                r"第1步（查分度值）：20 分度游标卡尺分度值为 $0.05\text{ mm}$。",
                rf"第2步（计算总毫米数）：${main_mm} + {idx_20}\times 0.05 = {no_zero_str}\text{{ mm}}$（不估读）。",
                rf"第3步（改正再换算）：从示值中减去带符号的零误差，得 ${cm_str}\text{{ cm}}$。",
            ),
        )
    main_mm = rng.choice([12, 23])
    idx_10 = rng.choice([4, 7])
    total_mm = main_mm + idx_10 * 0.1
    cm_str = f"{total_mm / 10:.2f}"
    return kc_spec(
        stem_zh=rf"用 10 分度游标卡尺（分度值 $0.1\text{{ mm}}$）测量工件长度，未发现零误差：主尺读数为 ${main_mm}\text{{ mm}}$，从游标零线起第 ${idx_10}$ 格末端对齐主尺刻线，该工件长度（单位：$\text{{cm}}$）应记为：",
        stem_en=rf"A 10-division vernier caliper ($0.1\text{{ mm}}$) reads main ${main_mm}\text{{ mm}}$ with vernier division ${idx_10}$ aligned. Recorded reading with no zero error in $\text{{cm}}$:",
        correct_zh=rf"${cm_str}\text{{ cm}}$",
        correct_en=rf"${cm_str}\text{{ cm}}$",
        distractors_zh=[
            rf"${(total_mm + 0.1) / 10:.2f}\text{{ cm}}$",
            rf"${total_mm:.1f}\text{{ cm}}$",
            rf"${main_mm / 10 + idx_10 * 0.002:.3f}\text{{ cm}}$",
        ],
        distractors_en=[
            rf"${(total_mm + 0.1) / 10:.2f}\text{{ cm}}$",
            rf"${total_mm:.1f}\text{{ cm}}$",
            rf"${main_mm / 10 + idx_10 * 0.002:.3f}\text{{ cm}}$",
        ],
        misc_codes=("hp_vernier_est_read_err", "hp_si_base_unit_mix", "formula_misapplied"),
        explanation_zh=rf"这把游标卡尺按分度值直接读数，${main_mm}\text{{ mm}} + {idx_10}\times 0.1\text{{ mm}} = {total_mm:.1f}\text{{ mm}} = {cm_str}\text{{ cm}}$（本题 10 分度游标记录到 $0.01\text{{ cm}}$，即保留两位小数）。",
        explanation_en=rf"For this vernier do not estimate an extra digit: ${main_mm} + {idx_10}\times 0.1 = {total_mm:.1f}\text{{ mm}} = {cm_str}\text{{ cm}}$.",
        steps_zh=(
            "检查主尺读数所在的刻线和游标零线的位置。",
            "用对齐的游标格数和分度值计算不足一毫米的部分。合并两次读数后再换单位，要保留到哪一位？",
            rf"这把游标卡尺按分度值直接读数，${main_mm}\text{{ mm}} + {idx_10}\times 0.1\text{{ mm}} = {total_mm:.1f}\text{{ mm}} = {cm_str}\text{{ cm}}$（本题 10 分度游标记录到 $0.01\text{{ cm}}$，即保留两位小数）。",
        ),
    )


def _hp_u07_t08_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    r_int = rng.choice([1, 2])
    r1, r2, r_ext = rng.choice([(12, 4, 3), (6, 6, 3), (12, 6, 4)])
    if unseen and r1 == r2:
        # The single load can use one branch value instead of a repeated equivalent.
        r_ext = r1
    i_tot = rng.choice([2, 3])
    e_val = i_tot * (r_ext + r_int)
    u_term = i_tot * r_ext
    if unseen:
        # Use the measured load voltage to infer current and emf.
        return kc_spec(
            stem_zh=rf"内阻为 $r={r_int}\,\Omega$ 的电源只接一个 $R={r_ext}\,\Omega$ 的电阻，理想电压表测得路端电压为 ${u_term}\text{{ V}}$。求干路电流 $I$ 和电源电动势 $E$。",
            stem_en=rf"A source with internal resistance $r={r_int}\,\Omega$ supplies a single $R={r_ext}\,\Omega$ load. An ideal voltmeter reads ${u_term}\text{{ V}}$ across the terminals. Find current $I$ and emf $E$.",
            correct_zh=rf"$I = {i_tot}\text{{ A}}$，$E = {e_val}\text{{ V}}$",
            correct_en=rf"$I = {i_tot}\text{{ A}}$, $E = {e_val}\text{{ V}}$",
            distractors_zh=[
                rf"$I = {fmt_frac(Fraction(u_term, r_ext + r_int))}\text{{ A}}$，$E = {u_term}\text{{ V}}$",
                rf"$I = {i_tot}\text{{ A}}$，$E = {u_term - i_tot * r_int}\text{{ V}}$",
                rf"$I = {i_tot}\text{{ A}}$，$E = {u_term}\text{{ V}}$",
            ],
            distractors_en=[
                rf"$I = {fmt_frac(Fraction(u_term, r_ext + r_int))}\text{{ A}}$, $E = {u_term}\text{{ V}}$",
                rf"$I = {i_tot}\text{{ A}}$, $E = {u_term - i_tot * r_int}\text{{ V}}$",
                rf"$I = {i_tot}\text{{ A}}$, $E = {u_term}\text{{ V}}$",
            ],
            misc_codes=(
                "hp_circuit_series_parallel_eq_err",
                "sign_inversion",
                "hp_internal_res_omitted",
            ),
            explanation_zh=rf"理想电压表不分流，负载电流为 $I=U/R={i_tot}\text{{ A}}$。电源电动势还要加上内阻的分压，故 $E=U+Ir={e_val}\text{{ V}}$。",
            explanation_en=rf"The ideal meter draws no current. From the load, $I=U/R={i_tot}\text{{ A}}$. Add the internal drop for $E=U+Ir={e_val}\text{{ V}}$.",
            steps_zh=(
                "电压表跨接在哪个元件上？它是否分走一部分干路电流？",
                "先由外电路求电流，再将电源内部电压降与路端电压一起列入回路方程。",
                rf"理想电压表不分流，负载电流为 $I=U/R={i_tot}\text{{ A}}$。电源电动势还要加上内阻的分压，故 $E=U+Ir={e_val}\text{{ V}}$。",
            ),
        )
    w_no_r = fmt_frac(Fraction(e_val, r_ext))
    w_ser = fmt_frac(Fraction(e_val, r1 + r2 + r_int))
    u_series = fmt_frac(Fraction(e_val * (r1 + r2), r1 + r2 + r_int))
    return kc_spec(
        stem_zh=rf"闭合电路中电源电动势 $E = {e_val}\text{{ V}}$、内阻 $r = {r_int}\,\Omega$，外电路将 $R_1 = {r1}\,\Omega$ 与 $R_2 = {r2}\,\Omega$ 并联接入电源，计算干路总电流 $I$ 与路端电压 $U$：",
        stem_en=rf"A source ($E={e_val}\text{{ V}}$, $r={r_int}\,\Omega$) feeds $R_1={r1}\,\Omega$ and $R_2={r2}\,\Omega$ in parallel. Find total current $I$ and terminal voltage $U$:",
        correct_zh=rf"$I = {i_tot}\text{{ A}}$，$U = {u_term}\text{{ V}}$",
        correct_en=rf"$I = {i_tot}\text{{ A}}$, $U = {u_term}\text{{ V}}$",
        distractors_zh=[
            rf"$I = {w_no_r}\text{{ A}}$，$U = {e_val}\text{{ V}}$",
            rf"$I = {w_ser}\text{{ A}}$，$U = {u_series}\text{{ V}}$",
            rf"$I = {i_tot}\text{{ A}}$，$U = {e_val + i_tot * r_int}\text{{ V}}$",
        ],
        distractors_en=[
            rf"$I = {w_no_r}\text{{ A}}$, $U = {e_val}\text{{ V}}$",
            rf"$I = {w_ser}\text{{ A}}$, $U = {u_series}\text{{ V}}$",
            rf"$I = {i_tot}\text{{ A}}$, $U = {e_val + i_tot * r_int}\text{{ V}}$",
        ],
        misc_codes=(
            "hp_internal_res_omitted",
            "hp_circuit_series_parallel_eq_err",
            "sign_inversion",
        ),
        explanation_zh=rf"先求并联外电阻 $R_{{\text{{外}}}} = \frac{{{r1}\times {r2}}}{{{r1}+{r2}}} = {r_ext}\,\Omega$；再由闭合电路欧姆定律得 $I = \frac{{E}}{{R_{{\text{{外}}}}+r}} = {i_tot}\text{{ A}}$，路端电压 $U = I R_{{\text{{外}}}} = {u_term}\text{{ V}}$。",
        explanation_en=rf"Parallel $R_{{\text{{ext}}}}={r_ext}\,\Omega$ gives $I={e_val}/({r_ext}+{r_int})={i_tot}\text{{ A}}$ and $U={u_term}\text{{ V}}$.",
        steps_zh=(
            rf"第1步（算并联外阻）：$R_{{\text{{外}}}} = \frac{{{r1}\cdot {r2}}}{{{r1}+{r2}}} = {r_ext}\,\Omega$。",
            "内阻与并联支路的等效电阻怎样连接？求出干路电流后，分别由负载电压和电源内部的电压降核对路端电压。",
            rf"先求并联外电阻 $R_{{\text{{外}}}} = \frac{{{r1}\times {r2}}}{{{r1}+{r2}}} = {r_ext}\,\Omega$；再由闭合电路欧姆定律得 $I = \frac{{E}}{{R_{{\text{{外}}}}+r}} = {i_tot}\text{{ A}}$，路端电压 $U = I R_{{\text{{外}}}} = {u_term}\text{{ V}}$。",
        ),
    )


def _hp_u07_t10_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    e_v = rng.choice([3.0, 6.0])
    i_sc = rng.choice([2.0, 3.0])
    r_v = round(e_v / i_sc, 2)
    if unseen:
        # Broken-axis / non-zero y-bottom intercept in U-I graph: e.g. U axis starts at U_min = 2.0 V, NOT 0!
        # Must compute r = |Delta U / Delta I|, NEVER blindly take E / I_bottom_intercept!
        return kc_spec(
            stem_zh=rf"伏安法测电动势 $E$ 和内阻 $r$ 时，某同学绘制的 $U$-$I$ 图线纵轴起点不是 $0\text{{ V}}$（而是从 $U_0 = {e_v / 2:.1f}\text{{ V}}$ 开始），图线纵轴截距为 $E = {e_v:.1f}\text{{ V}}$、与图框下沿相交处的电流为 $I_1 = {i_sc / 2:.1f}\text{{ A}}$。忽略仪表误差，怎样用图线求内阻 $r$：",
            stem_en=rf"With ideal meters on a voltage-versus-current graph, the vertical axis starts at $U_0={e_v / 2:.1f}\text{{ V}}$ (not $0$), voltage intercept $E={e_v:.1f}\text{{ V}}$ and bottom-edge current $I_1={i_sc / 2:.1f}\text{{ A}}$. How to compute $r$?",
            correct_zh=rf"用两点间电压差求 $r=(E-U_0)/I_1={r_v:.1f}\,\Omega$",
            correct_en=rf"Use the voltage drop between points for $r=(E-U_0)/I_1={r_v:.1f}\,\Omega$",
            distractors_zh=[
                rf"仍可直接用 $r = \frac{{E}}{{I_1}} = {e_v / (i_sc / 2):.1f}\,\Omega$ 求解",
                "纵轴不从 0 开始会导致纵轴截距不再等于电动势 $E$",
                "必须丢弃所有数据重新从 $U=0$ 开始做实验",
            ],
            distractors_en=[
                rf"Still compute $r = E / I_1 = {e_v / (i_sc / 2):.1f}\,\Omega$",
                "Voltage intercept no longer equals $E$ when bottom starts above 0",
                "Discard all data and repeat measurements starting at zero voltage",
            ],
            misc_codes=(
                "hp_exp_er_sys_bias_dir",
                "hp_xt_vt_slope_area_mix",
                "domain_boundary_omitted",
            ),
            explanation_zh=rf"图框底边对应电压 $U_0$，交点电流不是短路电流。直线斜率为 $-r$，故 $r=({e_v:.1f}-{e_v / 2:.1f})/{i_sc / 2:.1f}={r_v:.1f}\,\Omega$。",
            explanation_en=r"When the $U$-axis starts above $0$, the $I=0$ intercept still gives $E$, while $r$ must be $|\Delta U/\Delta I|$ instead of $E/I_{\text{edge}}$.",
            steps_zh=(
                r"第1步（查坐标原点）：检查 $U$ 轴起点是否为 $0$。",
                r"第2步（定截距读 $E$）：$I=0$ 处纵轴交点仍等于 $E$。",
                rf"图框底边对应电压 $U_0$，交点电流不是短路电流。直线斜率为 $-r$，故 $r=({e_v:.1f}-{e_v / 2:.1f})/{i_sc / 2:.1f}={r_v:.1f}\,\Omega$。",
            ),
        )
    return kc_spec(
        stem_zh=rf"在伏安法测电源电动势 $E$（约 ${e_v:.1f}\text{{ V}}$）和内阻 $r$（约 ${r_v:.1f}\,\Omega$）实验中，电压表内阻有限且直接跨接电源两端，理想电流表只测负载支路电流 $I$。以 $U$ 为纵轴、$I$ 为横轴，按纵截距与斜率的相反数估计两个参数，结果如何？",
        stem_en=rf"For a source ($E \approx {e_v:.1f}\text{{ V}}$, $r \approx {r_v:.1f}\,\Omega$), a finite-resistance voltmeter is across the source and the ideal ammeter reads only the load current $I$. For a graph of $U$ against $I$, how are the estimates from the vertical intercept and the negative of the slope biased?",
        correct_zh=r"截距给出的电动势和斜率绝对值给出的内阻均偏小",
        correct_en=r"Both the emf from the intercept and the resistance from the slope magnitude are underestimated",
        distractors_zh=[
            "纵轴截距表示路端电压平均值，横轴截距 $I_{\\text{短}}$ 表示外电路断路时的电流",
            "图线斜率绝对值等于外电路负载电阻 $R$，与电源内阻 $r$ 无关",
            "电压表分流只改变斜率，截距给出的电动势仍是真值",
        ],
        distractors_en=[
            "The vertical intercept gives the mean terminal voltage and the horizontal intercept gives the open-circuit current",
            "Magnitude of slope equals load resistance $R$, not $r$",
            "The voltmeter changes only the slope, leaving the emf estimate exact",
        ],
        misc_codes=("hp_exp_er_sys_bias_dir", "hp_xt_vt_slope_area_mix", "hp_volt_amp_in_out_bias"),
        explanation_zh=r"电压表内阻为 $R_V$，实际总电流为 $I+U/R_V$。由 $U=E-r(I+U/R_V)$ 得 $U=(E-rI)/(1+r/R_V)$，截距和斜率绝对值都被同一个大于 1 的因子除，故均偏小。",
        explanation_en=r"Current through the source is $I+U/R_V$. Thus $U=(E-rI)/(1+r/R_V)$ and both the intercept and the slope magnitude are reduced.",
        steps_zh=(
            r"第1步（分清电流）：负载电流加电压表电流才是通过电源的总电流。",
            r"第2步（列闭合电路方程）：$U=E-r(I+U/R_V)$。",
            r"第3步（解出截距和斜率）：$E$ 和 $r$ 的真值都要除以 $1+r/R_V$ 才得到测量值。",
        ),
    )


def _hp_u08_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    m = rng.choice([1, 2])
    if unseen:
        v1, v2 = rng.choice([(6, 4), (8, 6), (5, 3)])
        dt_s = "0.2"
        f_net = (v1 + v2) * m * 5
        f_ground = f_net + m * 10
        return kc_spec(
            stem_zh=rf"质量 $m = {m}\text{{ kg}}$ 的橡皮球以速率 ${v1}\text{{ m/s}}$ 竖直向下撞击水平地面后，以速率 ${v2}\text{{ m/s}}$ 竖直向上反弹，与地面碰撞接触时间 $\Delta t = {dt_s}\text{{ s}}$（$g = 10\text{{ m/s}}^2$），忽略空气阻力。用动量定理求地面给球的平均冲击力大小：",
            stem_en=rf"A ${m}\text{{ kg}}$ ball hits the floor downward at ${v1}\text{{ m/s}}$ and rebounds upward at ${v2}\text{{ m/s}}$ during $\Delta t={dt_s}\text{{ s}}$ ($g=10\text{{ m/s}}^2$). Neglect air resistance. Magnitude of the average force exerted by the floor:",
            correct_zh=rf"${f_ground}\text{{ N}}$",
            correct_en=rf"${f_ground}\text{{ N}}$",
            distractors_zh=[
                rf"${f_net}\text{{ N}}$",
                rf"${m * (v1 - v2) * 5 + m * 10}\text{{ N}}$",
                rf"${f_net - m * 10}\text{{ N}}$",
            ],
            distractors_en=[
                rf"${f_net}\text{{ N}}$",
                rf"${m * (v1 - v2) * 5 + m * 10}\text{{ N}}$",
                rf"${f_net - m * 10}\text{{ N}}$",
            ],
            misc_codes=(
                "hp_impulse_thm_net_force",
                "hp_momentum_scalar_add",
                "hp_vector_sign_unassigned",
            ),
            explanation_zh=rf"取竖直向上为正，动量定理对应合外力冲量：$(F_{{\text{{地}}}} - mg)\Delta t = m(v_2-v_1) = {m * (v1 + v2)}\text{{ N}}\cdot\text{{s}}$，得 $F_{{\text{{合}}}} = {f_net}\text{{ N}}$，故地面冲击力 $F_{{\text{{地}}}} = {f_net} + {m * 10} = {f_ground}\text{{ N}}$。",
            explanation_en=rf"Taking upward positive with negative incoming velocity, $(F_{{\text{{floor}}}} - mg)\Delta t = m(v_2 - v_1)$, so $F_{{\text{{floor}}}} = {f_net} + {m * 10} = {f_ground}\text{{ N}}$.",
            steps_zh=(
                rf"第1步（声明向上为正）：$v_1 = -{v1}\text{{ m/s}}$，$v_2 = +{v2}\text{{ m/s}}$。",
                rf"第2步（由合冲量求平均合力）：$F_{{\text{{合}}}} = \Delta p/\Delta t = {f_net}\text{{ N}}$。",
                rf"第3步（分离重力）：$F_{{\text{{地}}}} = F_{{\text{{合}}}} + mg = {f_ground}\text{{ N}}$。",
            ),
        )
    v0 = rng.choice([20, 30])
    f_avg = m * v0 * 10
    return kc_spec(
        stem_zh=rf"水平光滑冰面上，质量 $m = {m}\text{{ kg}}$ 的冰球以 $v_0 = {v0}\text{{ m/s}}$ 垂直撞击挡板后沿原路以原速率返回（重力与支持力抵消），撞击时间 $\Delta t = 0.1\text{{ s}}$。用动量定理求挡板对冰球的平均冲击力大小：",
        stem_en=rf"On frictionless ice, a ${m}\text{{ kg}}$ puck strikes a board head-on at $v_0={v0}\text{{ m/s}}$ and reverses direction at the same speed in $\Delta t=0.1\text{{ s}}$. Magnitude of the average force exerted by the board:",
        correct_zh=rf"${2 * f_avg}\text{{ N}}$",
        correct_en=rf"${2 * f_avg}\text{{ N}}$",
        distractors_zh=[
            "$0\\text{ N}$",
            rf"${f_avg}\text{{ N}}$",
            rf"${2 * m * v0}\text{{ N}}$",
        ],
        distractors_en=[
            "$0\\text{ N}$",
            rf"${f_avg}\text{{ N}}$",
            rf"${2 * m * v0}\text{{ N}}$",
        ],
        misc_codes=("hp_momentum_scalar_add", "hp_impulse_thm_net_force", "formula_misapplied"),
        explanation_zh=rf"取反弹方向为正，由动量定理 $F_{{\text{{平均}}}}\Delta t = m(+{v0}) - m(-{v0}) = {2 * m * v0}\text{{ N}}\cdot\text{{s}}$，故平均冲击力 $F_{{\text{{平均}}}} = \frac{{{2 * m * v0}}}{{0.1}} = {2 * f_avg}\text{{ N}}$。",
        explanation_en=rf"Taking rebound as positive, $F_{{\text{{avg}}}}\Delta t = 2mv_0 \implies F_{{\text{{avg}}}} = {2 * f_avg}\text{{ N}}$.",
        steps_zh=(
            r"第1步（一维方向赋正负）：初速 $-v_0$，末速 $+v_0$。",
            rf"第2步（计算矢量动量变化）：$\Delta p = {2 * m * v0}\text{{ kg}}\cdot\text{{m/s}}$。",
            rf"第3步（求平均冲击力）：$F = \Delta p/\Delta t = {2 * f_avg}\text{{ N}}$。",
        ),
    )


def _hp_u08_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    # Elastic 1D collision vs inelastic rebound collision!
    m1 = rng.choice([2, 3])
    m2 = m1 * 2
    if unseen:
        # Elastic head-on collision: m1 (v1 = 6) hits stationary m2=2*m1:
        # v1' = (m1 - m2)/(m1 + m2) * v1 = -1/3 * 6 = -2; v2' = 2*m1/(m1+m2) * v1 = 4!
        v1 = rng.choice([6, 9])
        v1_p = -v1 // 3
        v2_p = 2 * v1 // 3
        return kc_spec(
            stem_zh=rf"光滑水平面上质量 $m_1 = {m1}\text{{ kg}}$ 的小球 $A$ 以 $v_1 = {v1}\text{{ m/s}}$ 与静止的质量 $m_2 = {m2}\text{{ kg}}$ 的小球 $B$ 发生一维对心正碰（完全弹性碰撞），碰撞后两球的末速度 $v_1'$ 和 $v_2'$ 分别是（以 $A$ 初速度为正方向）：",
            stem_en=rf"On a smooth horizontal plane, taking the initial motion of the first ball as positive, $m_1={m1}\text{{ kg}}$ at $v_1={v1}\text{{ m/s}}$ makes a 1D elastic head-on collision with stationary $m_2={m2}\text{{ kg}}$. Final velocities $v_1', v_2'$:",
            correct_zh=rf"$v_1' = {v1_p}\text{{ m/s}}$，$v_2' = {v2_p}\text{{ m/s}}$",
            correct_en=rf"$v_1' = {v1_p}\text{{ m/s}}$, $v_2' = {v2_p}\text{{ m/s}}$",
            distractors_zh=[
                rf"$v_1' = 0$，$v_2' = {fmt_frac(Fraction(v1, 2))}\text{{ m/s}}$",
                rf"$v_1' = {v1 // 3}\text{{ m/s}}$，$v_2' = {v1 // 3}\text{{ m/s}}$",
                rf"$v_1' = {v1_p}\text{{ m/s}}$，$v_2' = {v1 // 3}\text{{ m/s}}$",
            ],
            distractors_en=[
                rf"$v_1' = 0$, $v_2' = {fmt_frac(Fraction(v1, 2))}\text{{ m/s}}$",
                rf"$v_1' = {v1 // 3}\text{{ m/s}}$, $v_2' = {v1 // 3}\text{{ m/s}}$",
                rf"$v_1' = {v1_p}\text{{ m/s}}$, $v_2' = {v1 // 3}\text{{ m/s}}$",
            ],
            misc_codes=(
                "hp_elastic_mass_ratio_rebound",
                "hp_inelastic_loss_err",
                "hp_momentum_scalar_add",
            ),
            explanation_zh=rf"弹性一维正碰同时满足动量守恒与动能守恒：$v_1' = \frac{{m_1-m_2}}{{m_1+m_2}}v_1 = -\frac{{1}}{{3}}\times {v1} = {v1_p}\text{{ m/s}}$（轻球反弹取负号），$v_2' = \frac{{2m_1}}{{m_1+m_2}}v_1 = {v2_p}\text{{ m/s}}$。",
            explanation_en=rf"Elastic 1D collision gives $v_1'=\frac{{m_1-m_2}}{{m_1+m_2}}v_1={v1_p}\text{{ m/s}}$ (rebounds) and $v_2'=\frac{{2m_1}}{{m_1+m_2}}v_1={v2_p}\text{{ m/s}}$.",
            steps_zh=(
                r"第1步（定正方向）：设碰撞前 $A$ 运动方向为正。",
                r"第2步，试用动量与动能两个守恒条件消去第二球的末速度，再判断第一球是否反弹。",
                rf"第3步，$v_1'=\frac{{{m1}-{m2}}}{{{m1}+{m2}}}\times {v1}={v1_p}\text{{ m/s}}$，$v_2' = \frac{{2\times {m1}}}{{{m1}+{m2}}}\times {v1} = {v2_p}\text{{ m/s}}$。",
            ),
        )
    # The signed momentum can be positive, zero, or negative.
    v1_i, v2_i = rng.choice([(8, 1), (10, 2), (7, 2), (6, 3), (5, 4), (4, 5)])
    p = m1 * v1_i - m2 * v2_i
    v = fmt_frac(Fraction(p, m1 + m2))
    wrong = [
        Fraction(m1 * v1_i + m2 * v2_i, m1 + m2),
        Fraction(v2_i - v1_i, 2),
        Fraction(m1 * v1_i, m1 + m2),
    ]
    distractors = [rf"${fmt_frac(x)}\text{{ m/s}}$" for x in wrong]
    return kc_spec(
        stem_zh=rf"在光滑水平面上，质量 $m_1 = {m1}\text{{ kg}}$ 的滑块以速率 ${v1_i}\text{{ m/s}}$ 向右运动，与质量 $m_2 = {m2}\text{{ kg}}$、以速率 ${v2_i}\text{{ m/s}}$ 向左运动的滑块正碰后粘在一起。以向右为正，求共同速度。",
        stem_en=rf"On a smooth horizontal surface, block $m_1={m1}\text{{ kg}}$ moving right at ${v1_i}\text{{ m/s}}$ collides head-on and sticks to $m_2={m2}\text{{ kg}}$ moving left at ${v2_i}\text{{ m/s}}$. Find their common velocity, taking right as positive.",
        correct_zh=rf"${v}\text{{ m/s}}$",
        correct_en=rf"${v}\text{{ m/s}}$",
        distractors_zh=distractors,
        distractors_en=distractors.copy(),
        misc_codes=("hp_momentum_scalar_add", "hp_vector_sign_unassigned", "formula_misapplied"),
        explanation_zh=rf"向左的速度分量为负。两滑块所受水平外冲量为零，粘合前后总动量相等，故 $v = \frac{{{m1}\times {v1_i} - {m2}\times {v2_i}}}{{{m1}+{m2}}} = {v}\text{{ m/s}}$。",
        explanation_en=rf"The leftward component is negative. With no horizontal external impulse, momentum conservation gives $v=({m1}\times {v1_i}-{m2}\times {v2_i})/({m1}+{m2})={v}\text{{ m/s}}$.",
        steps_zh=(
            "第1步，在同一正轴上画出两物体的初速度箭头，判断各自的符号。",
            "第2步，粘合后总动量由哪些质量和哪个速度决定？",
            rf"第3步，由 $m_1v_1+m_2v_2=(m_1+m_2)v$，得 $v=\frac{{{p}}}{{{m1 + m2}}}\text{{ m/s}}={v}\text{{ m/s}}$。",
        ),
    )


def _hp_u09_t05_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    lam = rng.choice([4, 8, 12])
    period = rng.choice([2, 4])
    spd = lam // period
    rising = rng.choice([True, False])
    # Position of the crest relative to the marked zero crossing sets the spatial slope.
    rightward = rising != unseen
    if unseen:
        end_zh, end_en = ("最高点", "maximum") if rising else ("最低点", "minimum")
        stem_zh = (
            rf"一列简谐横波沿 $x$ 轴传播，向右为正。波长 $\lambda={lam}\text{{ m}}$，周期 $T={period}\text{{ s}}$。"
            rf"在 $t=0$ 的波形上，原点处的质点 $O$ 恰在平衡位置，右侧最近的波峰在 $x={lam // 4}\text{{ m}}$。"
            rf"同步振动图显示，再过四分之一周期，$O$ 到达{end_zh}。"
        )
        stem_en = (
            rf"A sinusoidal transverse wave travels along the $x$ axis, positive to the right, with $\lambda={lam}\text{{ m}}$ and $T={period}\text{{ s}}$. "
            rf"At $t=0$ the particle $O$ at the origin is at equilibrium and the nearest crest on its right is at $x={lam // 4}\text{{ m}}$. "
            rf"Its synchronized displacement record reaches a {end_en} a quarter period later. "
        )
    else:
        move_zh, move_en = ("上", "upward") if rising else ("下", "downward")
        stem_zh = (
            rf"一列简谐横波沿 $x$ 轴传播，向右为正。$t=0$ 的波形图给出波长 $\lambda={lam}\text{{ m}}$，"
            rf"$x={lam // 2}\text{{ m}}$ 处质点 $P$ 恰在平衡位置，左侧 $x={lam // 4}\text{{ m}}$ 处为波峰。"
            rf"振动图显示，同一时刻 $P$ 向{move_zh}运动，周期 $T={period}\text{{ s}}$。"
        )
        stem_en = (
            rf"A sinusoidal transverse wave travels along the $x$ axis, positive to the right. At $t=0$ its profile shows $\lambda={lam}\text{{ m}}$, "
            rf"particle $P$ at equilibrium at $x={lam // 2}\text{{ m}}$ and a crest at $x={lam // 4}\text{{ m}}$. "
            rf"The time record shows $P$ moving {move_en} at that instant and the period is $T={period}\text{{ s}}$. "
        )

    def option(right: bool, speed: int, dx: int, *, english: bool = False) -> str:
        axis = "+x" if right else "-x"
        values = rf"$v={speed}\text{{ m/s}}$, $\Delta x={dx}\text{{ m}}$"
        return (rf"Along ${axis}$, " if english else rf"沿 ${axis}$ 传播，") + values

    if unseen:
        ask_zh = r"求传播方向、波速大小和上述四分之一周期内质点的水平位移 $\Delta x$。"
        ask_en = r"Find the propagation direction, speed and the particle's horizontal displacement $\Delta x$ over that quarter period."
        drift = lam // 4
    else:
        ask_zh = r"求传播方向、波速大小和该质点在一个周期内的水平位移 $\Delta x$。"
        ask_en = r"Find the direction of propagation, speed and the marked particle's horizontal displacement $\Delta x$ over one period."
        drift = lam
    wrong = [
        (not rightward, spd, 0),
        (rightward, spd, drift if rightward else -drift),
        (rightward, lam * period, 0),
    ]
    side_zh, side_en = ("右", "right") if unseen else ("左", "left")
    motion_zh, motion_en = ("上", "up") if rising else ("下", "down")
    wave_zh, wave_en = ("右", "right") if rightward else ("左", "left")
    solution = (
        rf"初始时{side_zh}侧紧邻的绳段较高，标记点向{motion_zh}运动，因此波形向{wave_zh}平移。"
        rf"波速 $v=\lambda/T={spd}\text{{ m/s}}$。质点只做竖直振动，水平位移为零。"
    )
    return kc_spec(
        stem_zh=stem_zh + ask_zh,
        stem_en=stem_en + ask_en,
        correct_zh=option(rightward, spd, 0),
        correct_en=option(rightward, spd, 0, english=True),
        distractors_zh=[option(*args) for args in wrong],
        distractors_en=[option(*args, english=True) for args in wrong],
        misc_codes=(
            "hp_wave_multi_sol_dir_err",
            "hp_wave_particle_drift_err",
            "hp_dim_homogeneity_exp_err",
        ),
        explanation_zh=solution,
        explanation_en=(
            rf"The profile is higher just to the {side_en}. The marked particle initially moves {motion_en}, so the profile moves {wave_en}. "
            rf"The speed is $\lambda/T={spd}\text{{ m/s}}$. The particle only oscillates vertically, hence $\Delta x=0$."
        ),
        steps_zh=(
            "第1步，在空间快照上标出过零点两边的位移符号，再看同一质点怎样离开平衡位置。",
            "第2步，试着向两侧平移波形，检查哪一种与振动记录吻合。分清波峰与质点。",
            "第3步，" + solution,
        ),
    )


def _hp_u09_t08_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    n_idx = rng.choice([2, r"\sqrt{2}"])
    critical = 30 if n_idx == 2 else 45
    deg = rf"{critical}^\circ"
    if unseen:
        angle = rng.choice([40, 50])
        normal = rng.choice([True, False])
        incidence = angle if normal else 90 - angle
        above = incidence > critical
        base_zh, base_en = ("入射点处的法线", "the normal") if normal else ("界面", "the surface")
        zh = ["仅甲发生全反射", "仅乙发生全反射", "甲、乙都不发生全反射", "甲、乙都发生全反射"]
        en = [
            "Only A undergoes total internal reflection",
            "Only B undergoes total internal reflection",
            "Neither undergoes total internal reflection",
            "Both undergo total internal reflection",
        ]
        right, wrong = (0, (1, 2, 3)) if above else (2, (1, 0, 3))
        outcome = "大于临界角，甲发生全反射" if above else "小于临界角，甲有折射光进入空气"
        result = (
            "is above the critical angle and A is totally reflected"
            if above
            else "is below the critical angle and A transmits into air"
        )
        solution = (
            rf"甲从光密介质射向光疏介质，临界角由 $\sin C=1/n$ 得 $C={deg}$。"
            rf"入射角 ${incidence}^\circ$ {outcome}。乙由空气射向玻璃，不能全反射。"
        )
        return kc_spec(
            stem_zh=rf"玻璃对空气的相对折射率为 ${n_idx}$。两束入射光与{base_zh}的夹角都是 ${angle}^\circ$，甲从玻璃射向空气，乙从空气射向玻璃。哪束光能发生全反射？",
            stem_en=rf"Glass has index ${n_idx}$ relative to air. Two rays each make an angle of ${angle}^\circ$ with {base_en} at a plane interface. A goes from glass toward air and B from air toward glass. Which undergoes total internal reflection?",
            correct_zh=zh[right],
            correct_en=en[right],
            distractors_zh=[zh[i] for i in wrong],
            distractors_en=[en[i] for i in wrong],
            misc_codes=(
                "hp_tir_dense_to_rare_invert",
                "hp_refract_angle_interface_mix",
                "domain_boundary_omitted",
            ),
            explanation_zh=solution,
            explanation_en=rf"For A the critical angle is ${deg}$. The incidence angle ${incidence}^\circ$ {result}. B travels toward the higher index and cannot undergo total internal reflection.",
            steps_zh=(
                "第1步，沿两条光线分别标出入射侧和出射侧的折射率。",
                "第2步，核实给出的角以哪条线为基准，再检查折射定律是否有解。",
                "第3步，" + solution,
            ),
        )
    solution = (
        rf"从光密介质射向光疏介质。令折射角达到 $90^\circ$，由 $\sin C=1/{n_idx}$ 得 $C={deg}$。"
        r"教材把 $i=C$ 的掠射极限计入全反射条件，$i>C$ 时不存在向第二介质内部传播的折射光线。"
    )
    return kc_spec(
        stem_zh=rf"透明介质对空气的相对折射率为 $n={n_idx}$。按高中教材的临界约定，哪项正确描述了全反射条件？",
        stem_en=rf"A medium has index $n={n_idx}$ relative to air. Including the critical grazing limit, which statement correctly describes total internal reflection?",
        correct_zh=rf"介质射向空气，临界角为 ${deg}$，入射角应大于或等于临界角",
        correct_en=rf"From the medium toward air, $C={deg}$ and the angle to the normal must be at least $C$",
        distractors_zh=[
            rf"空气射向介质，临界角为 ${deg}$，入射角应大于或等于临界角",
            rf"介质射向空气，临界角为 ${90 - critical}^\circ$，光与界面的夹角越大越容易全反射",
            rf"介质射向空气，临界角为 ${deg}$，入射角应小于或等于临界角",
        ],
        distractors_en=[
            rf"From air toward the medium, $C={deg}$ and the angle to the normal must be at least $C$",
            rf"From the medium toward air, $C={90 - critical}^\circ$ and a larger angle to the surface favors total internal reflection",
            rf"From the medium toward air, $C={deg}$ and the angle to the normal must be at most $C$",
        ],
        misc_codes=(
            "hp_tir_dense_to_rare_invert",
            "hp_refract_angle_interface_mix",
            "domain_boundary_omitted",
        ),
        explanation_zh=solution,
        explanation_en=rf"Only propagation toward the lower index qualifies. $\sin C=1/{n_idx}$ gives $C={deg}$. Equality is the grazing limit. Above it no transmitted ray carries energy into air.",
        steps_zh=(
            "第1步，考虑增大入射角时，另一侧的折射角如何变化。",
            "第2步，标出法线。在折射定律中将折射角取到掠射极限，检查此后两侧角度的取值范围。",
            "第3步，" + solution,
        ),
    )


def _hp_u10_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    v_val = rng.choice([20, 50])
    if unseen:
        # Compare a purely magnetic flight with one having specified nonmagnetic work.
        work = rng.choice([-0.30, 0.30])
        energy = v_val**2 / 1000
        end = energy + work

        def pair(speed: int, kinetic: float) -> str:
            return rf"${speed}\text{{ m/s}}$, ${kinetic:.2f}\text{{ J}}$"

        wrong = [pair(v_val + 10, end), pair(v_val, energy - work), pair(v_val, energy)]
        solution = (
            rf"甲只受磁场力，瞬时功率为零，末速率为 ${v_val}\text{{ m/s}}$。"
            rf"两者初动能均为 ${energy:.2f}\text{{ J}}$。乙的动能变化等于额外力的功，末动能为 ${end:.2f}\text{{ J}}$。"
        )
        return kc_spec(
            stem_zh=(
                rf"两个质量均为 $2.0\text{{ g}}$ 的带电小球以速率 ${v_val}\text{{ m/s}}$ 进入静态非匀强磁场，"
                rf"甲只受磁场力。乙还受一个额外的力，它在观测时段做功 ${work:+.2f}\text{{ J}}$。"
                "忽略其他作用。分别求甲的末速率和乙的末动能。"
            ),
            stem_en=(
                rf"Two charged beads, each of mass $2.0\text{{ g}}$, enter a static nonuniform magnetic field at ${v_val}\text{{ m/s}}$. "
                rf"Only the magnetic force acts on A. An additional force does ${work:+.2f}\text{{ J}}$ of work on B over the observed interval. "
                "Ignore other interactions. Find A's final speed and B's final kinetic energy, in that order."
            ),
            correct_zh=pair(v_val, end),
            correct_en=pair(v_val, end),
            distractors_zh=wrong,
            distractors_en=wrong.copy(),
            misc_codes=("hp_lorentz_work_nonzero", "formula_misapplied", "domain_boundary_omitted"),
            explanation_zh=solution,
            explanation_en=(
                rf"The magnetic force has zero instantaneous power, so A retains its speed of ${v_val}\text{{ m/s}}$. "
                rf"Adding the extra work to B's initial ${energy:.2f}\text{{ J}}$ gives ${end:.2f}\text{{ J}}$."
            ),
            steps_zh=(
                "第1步，分别列出两球的受力，判断各力与瞬时速度的关系。",
                "第2步，换算质量单位。用初动能与各力做的功求末动能，区分速度方向与速率。",
                "第3步，" + solution,
            ),
        )
    solution = (
        r"任意时刻都有 $P_B=q(\vec v\times\vec B)\cdot\vec v=0$。"
        rf"半周内磁场力也没有做功，末速率仍为 ${v_val}\text{{ m/s}}$。"
        "对整根运动导线，安培力可以做机械功，能量交换还涉及电源或外力。"
    )
    return kc_spec(
        stem_zh=(
            rf"带电粒子以速率 ${v_val}\text{{ m/s}}$ 斜射入匀强磁场，只受磁场力，沿等螺距螺旋线运动。"
            "判断磁场力的瞬时功率和半周后的速率，再判断运动导线所受安培力能否做机械功。"
        ),
        stem_en=(
            rf"A charged particle enters a uniform magnetic field obliquely at ${v_val}\text{{ m/s}}$ and follows a helix under the magnetic force alone. "
            "Identify the instantaneous magnetic power, the speed after half a turn and whether the force on a moving current-carrying wire can do mechanical work."
        ),
        correct_zh=rf"功率恒为零，速率为 ${v_val}\text{{ m/s}}$，安培力可以做功",
        correct_en=rf"Instantaneous power stays zero, the speed remains ${v_val}\text{{ m/s}}$, the force on the wire can do work",
        distractors_zh=[
            rf"功率始终为正，速率增至 ${2 * v_val}\text{{ m/s}}$，安培力可以做功",
            rf"功率有正有负，速率降至 ${v_val // 2}\text{{ m/s}}$，安培力可以做功",
            rf"功率恒为零，速率为 ${v_val}\text{{ m/s}}$，安培力也不能做功",
        ],
        distractors_en=[
            rf"Power stays positive, the speed rises to ${2 * v_val}\text{{ m/s}}$, the force on the wire can do work",
            rf"Power changes sign, the speed drops to ${v_val // 2}\text{{ m/s}}$, the force on the wire can do work",
            rf"Instantaneous power stays zero, the speed remains ${v_val}\text{{ m/s}}$, the force on the wire cannot do work",
        ],
        misc_codes=(
            "hp_lorentz_work_nonzero",
            "hp_work_angle_cos_omitted",
            "domain_boundary_omitted",
        ),
        explanation_zh=solution,
        explanation_en=(
            rf"Magnetic power $q(\vec v\times\vec B)\cdot\vec v$ vanishes at every instant. The particle keeps its speed of ${v_val}\text{{ m/s}}$. "
            "The force on the wire can do mechanical work, with energy exchanged through the circuit or an external agent."
        ),
        steps_zh=(
            "第1步，画出螺旋线上一点的速度和磁场力，比较两者的方向。",
            "第2步，考虑瞬时功率怎样影响速率，再判断导线整体的速度和载流粒子的速度是否相同。",
            "第3步，" + solution,
        ),
    )


def _hp_u10_t09_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    n_turns = rng.choice([100, 200])
    s_cm2 = rng.choice([200, 400])

    db_dt = rng.choice([1, 2])
    s_val_m2 = Fraction(s_cm2, 10_000)
    e_ans = int(n_turns * s_val_m2 * db_dt)
    if unseen:
        # The angle is measured from the plane. All sampled EMFs are even before projection.
        e_tilt = e_ans // 2
        return kc_spec(
            stem_zh=rf"匝数 $N = {n_turns}$ 匝、单匝面积 $S = {float(s_val_m2):.2f}\text{{ m}}^2$ 的闭合线圈固定在匀强磁场中，磁场方向与线圈平面夹角为 $30^\circ$（$\sin 30^\circ = 0.5$），磁场方向不变，磁感应强度大小均匀增加，变化率为 $\frac{{\Delta B}}{{\Delta t}} = {db_dt}\text{{ T/s}}$，求感生电动势大小：",
            stem_en=rf"A ${n_turns}$-turn coil ($S={float(s_val_m2):.2f}\text{{ m}}^2$) has its plane fixed at $30^\circ$ to a uniform field of fixed direction increasing at $\Delta B/\Delta t={db_dt}\text{{ T/s}}$. Induced EMF:",
            correct_zh=rf"${e_tilt}\text{{ V}}$",
            correct_en=rf"${e_tilt}\text{{ V}}$",
            distractors_zh=[
                rf"${e_ans}\text{{ V}}$",
                rf"${fmt_frac(Fraction(e_tilt, n_turns))}\text{{ V}}$",
                rf"${fmt_frac(Fraction(e_ans, 2))}\sqrt{{3}}\text{{ V}}$",
            ],
            distractors_en=[
                rf"${e_ans}\text{{ V}}$",
                rf"${fmt_frac(Fraction(e_tilt, n_turns))}\text{{ V}}$",
                rf"${fmt_frac(Fraction(e_ans, 2))}\sqrt{{3}}\text{{ V}}$",
            ],
            misc_codes=(
                "domain_boundary_omitted",
                "hp_faraday_turns_n_drop",
                "hp_flux_area_proj_angle_err",
            ),
            explanation_zh=rf"磁场与线圈平面夹角 $30^\circ$ 时线圈在垂直磁场方向的平面上的投影面积 $S_\perp = S\sin 30^\circ = {float(s_val_m2) / 2:.2f}\text{{ m}}^2$，故 $E = N S_\perp \frac{{\Delta B}}{{\Delta t}} = {n_turns}\times {float(s_val_m2) / 2:.2f}\times {db_dt} = {e_tilt}\text{{ V}}$。",
            explanation_en=rf"Effective perpendicular projection $S_\perp = S\sin 30^\circ$ yields $E = N S_\perp \frac{{\Delta B}}{{\Delta t}} = {e_tilt}\text{{ V}}$.",
            steps_zh=(
                rf"第1步（算垂直有效投影面积）：$S_\perp = S\sin 30^\circ = {float(s_val_m2) / 2:.2f}\text{{ m}}^2$。",
                r"第2步（切记乘总匝数 $N$）：$E = N S_\perp \frac{\Delta B}{\Delta t}$。",
                rf"第3步（求感生电动势）：$E = {e_tilt}\text{{ V}}$。",
            ),
        )
    return kc_spec(
        stem_zh=rf"匝数 $N = {n_turns}$ 匝、每匝面积 $S={s_cm2}\,\mathrm{{cm^2}}$ 的金属线圈固定，线圈平面垂直于匀强磁场，若磁场方向不变，磁感应强度大小均匀增大且斜率 $\frac{{\Delta B}}{{\Delta t}} = {db_dt}\text{{ T/s}}$，则线圈中产生的感生电动势大小为：",
        stem_en=rf"A ${n_turns}$-turn coil ($S={s_cm2}\,\mathrm{{cm^2}}$) is fixed normal to a uniform magnetic field of fixed direction, with field magnitude increasing at $\Delta B/\Delta t={db_dt}\text{{ T/s}}$. Induced EMF $E$:",
        correct_zh=rf"${e_ans}\text{{ V}}$",
        correct_en=rf"${e_ans}\text{{ V}}$",
        distractors_zh=[
            rf"${fmt_frac(s_val_m2 * db_dt)}\text{{ V}}$",
            rf"${e_ans * 10_000}\text{{ V}}$",
            rf"${e_ans // 2}\text{{ V}}$",
        ],
        distractors_en=[
            rf"${fmt_frac(s_val_m2 * db_dt)}\text{{ V}}$",
            rf"${e_ans * 10_000}\text{{ V}}$",
            rf"${e_ans // 2}\text{{ V}}$",
        ],
        misc_codes=(
            "hp_faraday_turns_n_drop",
            "hp_dim_homogeneity_exp_err",
            "hp_flux_area_proj_angle_err",
        ),
        explanation_zh=rf"每匝面积 ${s_cm2}\,\mathrm{{cm^2}}={float(s_val_m2):.2f}\,\mathrm{{m^2}}$，各匝感应电动势串联相加：$E = N S \frac{{\Delta B}}{{\Delta t}} = {n_turns}\times {float(s_val_m2):.2f}\times {db_dt} = {e_ans}\text{{ V}}$。",
        explanation_en=rf"Adding the EMFs of the $N$ turns gives $E = N S \frac{{\Delta B}}{{\Delta t}} = {n_turns}\times {float(s_val_m2):.2f}\times {db_dt} = {e_ans}\text{{ V}}$.",
        steps_zh=(
            r"第1步（判垂直有效面积）：磁场垂直线圈，$S_\perp = S$。",
            rf"第2步（代入匝数与变化率）：$E = {n_turns}\times {float(s_val_m2):.2f}\times {db_dt}$。",
            rf"第3步（算出电动势）：$E = {e_ans}\text{{ V}}$。",
        ),
    )


def _hp_u10_t10_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        # Conductor rod slides distance x across rails of width L in uniform B, total resistance R_tot = R_1 + r:
        # q = B * L * x / R_tot (does NOT depend on time dt or whether v is constant!)
        b_t, l_m, x_m = rng.choice(
            [(1, 1, 4), (2, 1, 2), (1, 2, 1), (2, 2, 3), (3, 1, 2), (2, 2, 2)]
        )
        r1, r2 = 3, 1
        q_rod = b_t * l_m * x_m / (r1 + r2)
        return kc_spec(
            stem_zh=rf"间距 $L = {l_m}\text{{ m}}$ 的光滑平行金属导轨处于磁感应强度 $B = {b_t}\text{{ T}}$ 的垂直匀强磁场中，导轨左端接电阻 $R = {r1}\,\Omega$，一电阻为 $r = {r2}\,\Omega$ 的导体棒在变力拉动下与导轨垂直并始终良好接触，沿导轨向右变速滑过距离 $x = {x_m}\text{{ m}}$。忽略导轨电阻和自感，求该过程中通过导体棒横截面的电磁感应电荷量 $q$：",
            stem_en=rf"A rod ($r={r2}\,\Omega$) slides $x={x_m}\text{{ m}}$ in one direction with varying speed, bridging ideal rails at right angles ($L={l_m}\text{{ m}}$, load $R={r1}\,\Omega$) with negligible inductance in a perpendicular uniform field $B={b_t}\text{{ T}}$. Total induced charge $q$:",
            correct_zh=rf"${q_rod:g}\text{{ C}}$",
            correct_en=rf"${q_rod:g}\text{{ C}}$",
            distractors_zh=[
                rf"${fmt_frac(Fraction(b_t * l_m * x_m, r1))}\text{{ C}}$",
                rf"${b_t * l_m * x_m}\text{{ C}}$",
                "因导体棒做变速运动且时间 $\\Delta t$ 未知，电荷量 $q$ 无法求解",
            ],
            distractors_en=[
                rf"${fmt_frac(Fraction(b_t * l_m * x_m, r1))}\text{{ C}}$",
                rf"${b_t * l_m * x_m}\text{{ C}}$",
                "Cannot solve without velocity profile or $\\Delta t$",
            ],
            misc_codes=(
                "hp_internal_res_omitted",
                "hp_circuit_series_parallel_eq_err",
                "hp_rod_charge_q_avg_vs_inst",
            ),
            explanation_zh=rf"求感应电荷量用平均电动势与全电路总电阻：$q = \bar{{I}}\Delta t = \frac{{|\Delta\Phi|}}{{R_{{\text{{总}}}}}} = \frac{{B L x}}{{R + r}} = \frac{{{b_t}\times {l_m}\times {x_m}}}{{{r1}+{r2}}} = {q_rod:g}\text{{ C}}$，在位移、场和电阻都不变时，与运动快慢及 $\Delta t$ 无关！",
            explanation_en=rf"Induced charge $q = \frac{{|\Delta\Phi|}}{{R_{{\text{{tot}}}}}} = \frac{{BLx}}{{R+r}} = {q_rod:g}\text{{ C}}$, independent of speed or $\Delta t$.",
            steps_zh=(
                rf"第1步（算磁通量变化）：$|\Delta\Phi| = B L x = {b_t * l_m * x_m}\text{{ Wb}}$。",
                rf"第2步（用全电路总电阻）：$R_{{\text{{总}}}} = R + r = {r1 + r2}\,\Omega$。",
                rf"第3步（无关时间求 $q$）：$q = \frac{{|\Delta\Phi|}}{{R_{{\text{{总}}}}}} = {q_rod:g}\text{{ C}}$。",
            ),
        )
    n_t = rng.choice([10, 20])
    dphi = rng.choice([Fraction(2, 10), Fraction(4, 10)])
    r_coil, r_ext = rng.choice([(2, 3), (3, 1), (4, 1)])
    r_tot = r_coil + r_ext
    q_ans = n_t * dphi / r_tot
    return kc_spec(
        stem_zh=rf"一个匝数 $N = {n_t}$ 匝的线圈自身电阻 $r = {r_coil}\,\Omega$，与定值电阻 $R = {r_ext}\,\Omega$ 组成串联闭合回路，忽略自感。每匝磁通量同向单调变化，变化量的绝对值为 $|\Delta\Phi| = {float(dphi):.1f}\text{{ Wb}}$，求流过外电阻的电磁感应电荷量 $q$：",
        stem_en=rf"A ${n_t}$-turn coil ($r={r_coil}\,\Omega$) with negligible inductance in series with $R={r_ext}\,\Omega$ undergoes the same monotonic change in flux through each turn $|\Delta\Phi|={float(dphi):.1f}\text{{ Wb}}$. Total induced charge $q$:",
        correct_zh=rf"${fmt_frac(q_ans)}\text{{ C}}$",
        correct_en=rf"${fmt_frac(q_ans)}\text{{ C}}$",
        distractors_zh=[
            rf"${fmt_frac(dphi / r_tot)}\text{{ C}}$",
            rf"${fmt_frac(n_t * dphi / r_ext)}\text{{ C}}$",
            rf"${fmt_frac(n_t * dphi / r_coil)}\text{{ C}}$",
        ],
        distractors_en=[
            rf"${fmt_frac(dphi / r_tot)}\text{{ C}}$",
            rf"${fmt_frac(n_t * dphi / r_ext)}\text{{ C}}$",
            rf"${fmt_frac(n_t * dphi / r_coil)}\text{{ C}}$",
        ],
        misc_codes=(
            "hp_faraday_turns_n_drop",
            "hp_internal_res_omitted",
            "hp_circuit_series_parallel_eq_err",
        ),
        explanation_zh=rf"这里忽略自感，平均电流等于平均电动势除以全电路总电阻 $R_{{\text{{总}}}} = R + r = {r_tot}\,\Omega$，且必须乘总匝数 $N$：$q = N\frac{{|\Delta\Phi|}}{{R+r}} = {n_t}\times\frac{{{float(dphi):.1f}}}{{{r_tot}}} = {fmt_frac(q_ans)}\text{{ C}}$。",
        explanation_en=rf"Charge $q = N\frac{{|\Delta\Phi|}}{{R+r}} = {fmt_frac(q_ans)}\text{{ C}}$ using both turns $N$ and total resistance $R+r$.",
        steps_zh=(
            rf"第1步（加全电路总阻）：$R_{{\text{{总}}}} = {r_ext} + {r_coil} = {r_tot}\,\Omega$。",
            rf"第2步（求 $N$ 匝的磁通链变化量大小）：$N|\Delta\Phi| = {n_t}\times {float(dphi):.1f} = {float(n_t * dphi):g}\text{{ Wb}}$。",
            rf"第3步（求总电量）：$q = {fmt_frac(q_ans)}\text{{ C}}$。",
        ),
    )


def _hp_u11_t02_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    e_m = rng.choice([220, 311])
    if unseen:
        return kc_spec(
            stem_zh=rf"理想交流发电机只有一对磁极，电动势 $e = {e_m}\sin(100\pi t)\text{{ V}}$，时间用秒。接纯电阻，依次为以下任务选直接使用的特征值。计算电热丝在前 10 s 的发热量，计算从计时起线圈转过 $90^\circ$ 时段内的净电荷量，读适用的标准交流电压表。最后把负载换成理想电容器，求它承受的电压最大值。选出依次正确的三类数值和最后的电压。",
            stem_en=rf"An ideal one-pole-pair generator has $e={e_m}\sin(100\pi t)\text{{ V}}$ with $t$ in seconds. With a resistive load, choose the values used directly for heating over the first 10 s, net charge during the first $90^\circ$ of rotation, and the reading of a suitable standard AC voltmeter. Then replace the load with an ideal capacitor. Select the three types in order and the maximum voltage across this capacitor.",
            correct_zh=f"有效值、区间平均值、有效值，{e_m} V",
            correct_en=f"RMS, interval mean, RMS, {e_m} V",
            distractors_zh=[
                f"峰值、区间平均值、有效值，{e_m} V",
                f"有效值、有效值、区间平均值，{e_m} V",
                f"有效值、区间平均值、有效值，{2 * e_m} V",
            ],
            distractors_en=[
                f"Peak, interval mean, RMS, {e_m} V",
                f"RMS, RMS, interval mean, {e_m} V",
                f"RMS, interval mean, RMS, {2 * e_m} V",
            ],
            misc_codes=(
                "hp_ac_four_values_heat_charge",
                "hp_rod_charge_q_avg_vs_inst",
                "domain_boundary_omitted",
            ),
            explanation_zh=rf"10 s 内包含 500 个周期，电阻发热按等效直流计算。通过的净电荷为 $q=\bar I\Delta t$，这里取第一段四分之一周期的平均电流。交流表示数为有效值，理想电容器直接接电源时电压的峰值是 {e_m} V。",
            explanation_en=rf"Ten seconds span 500 cycles. Use RMS for heating and for the meter. Net charge uses the signed mean current over the specified quarter cycle. The maximum capacitor voltage is the source peak of {e_m} V.",
            steps_zh=(
                "第1步，求出电周期，分别标出发热和电荷计量采用的时段。",
                "第2步，比较电流的有向面积与电流平方的面积，再确定交流表的标度。",
                f"第3步，10 s 发热用有效值，四分之一周期净电荷用该区间平均值，表读有效值。电压最大值为 {e_m} V。",
            ),
        )
    mean_square = fmt_frac(Fraction(e_m**2, 2))
    return kc_spec(
        stem_zh=rf"正弦电压的峰值为 {e_m} V，接在定值电阻上。求整周期热量所用的电压有效值的平方，再选出求指定时段净电荷量时直接乘以时长的电流值。",
        stem_en=rf"A sinusoidal voltage with peak {e_m} V is applied to a fixed resistor. Find the squared RMS voltage for full-cycle heating, and the current value to multiply by the duration of any specified interval to obtain net charge.",
        correct_zh=rf"${mean_square}\text{{ V}}^2$，该时段有向平均电流",
        correct_en=rf"${mean_square}\text{{ V}}^2$, signed interval mean current",
        distractors_zh=[
            rf"${e_m**2}\text{{ V}}^2$，该时段有向平均电流",
            rf"${mean_square}\text{{ V}}^2$，整周期有效电流",
            rf"${fmt_frac(Fraction(e_m**2, 4))}\text{{ V}}^2$，该时段有向平均电流",
        ],
        distractors_en=[
            rf"${e_m**2}\text{{ V}}^2$, signed interval mean current",
            rf"${mean_square}\text{{ V}}^2$, full-cycle RMS current",
            rf"${fmt_frac(Fraction(e_m**2, 4))}\text{{ V}}^2$, signed interval mean current",
        ],
        misc_codes=(
            "hp_ac_four_values_heat_charge",
            "hp_rod_charge_q_avg_vs_inst",
            "formula_misapplied",
        ),
        explanation_zh=rf"正弦电压的平方在整周期内的平均值是峰值平方的一半，即 ${mean_square}\text{{ V}}^2$。有向电流随时间的累积给出净电荷量，等于这段时间的平均电流乘以时长。",
        explanation_en=rf"The cycle mean of squared sinusoidal voltage is half the squared peak, ${mean_square}\text{{ V}}^2$. Net charge equals the signed interval mean current times the interval duration.",
        steps_zh=(
            "第1步，区分电流的方向与电阻发热的正负。",
            "第2步，考虑正弦函数平方在一周期内的平均值。",
            f"电压有效值的平方为 $\\frac{{({e_m}\\text{{ V}})^2}}{{2}}={mean_square}\\text{{ V}}^2$。净电荷量等于该时段有向平均电流乘以时长。",
        ),
    )


def _hp_u11_t05_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    n1, n2 = 5, 1
    u1 = rng.choice([220, 110])
    u2 = u1 // n1
    if unseen:
        # Both windings feed resistive loads at the same time.
        p2, p3 = rng.choice([(40, 60), (30, 70), (25, 55), (60, 72)])
        p1 = p2 + p3
        i1 = fmt_frac(Fraction(p1, u1))
        return kc_spec(
            stem_zh=rf"某理想变压器接在有效值为 $U_1 = {u1}\text{{ V}}$ 的正弦交流电源上，设有两个独立副线圈，两组负载均为纯电阻，工作时各自输出功率分别为 $P_2 = {p2}\text{{ W}}$ 和 $P_3 = {p3}\text{{ W}}$。由多副线圈功率守恒求原线圈输入电功率 $P_1$ 与原线圈电流有效值 $I_1$：",
            stem_en=rf"An ideal transformer (RMS primary $U_1={u1}\text{{ V}}$) has two secondary coils feeding resistive loads at $P_2={p2}\text{{ W}}$ and $P_3={p3}\text{{ W}}$. Primary input power $P_1$ and current $I_1$:",
            correct_zh=rf"$P_1 = {p1}\text{{ W}}$，$I_1 = {i1}\text{{ A}}$",
            correct_en=rf"$P_1 = {p1}\text{{ W}}$, $I_1 = {i1}\text{{ A}}$",
            distractors_zh=[
                rf"$P_1 = {p2}\text{{ W}}$，$I_1 = {fmt_frac(Fraction(p2, u1))}\text{{ A}}$",
                rf"$P_1={p3}\,\mathrm{{W}}$，$I_1={fmt_frac(Fraction(p3, u1))}\,\mathrm{{A}}$",
                rf"$P_1={p1}\,\mathrm{{W}}$，$I_1={fmt_frac(Fraction(p1, 2 * u1))}\,\mathrm{{A}}$",
            ],
            distractors_en=[
                rf"$P_1 = {p2}\text{{ W}}$, $I_1 = {fmt_frac(Fraction(p2, u1))}\text{{ A}}$",
                rf"$P_1={p3}\,\mathrm{{W}}$, $I_1={fmt_frac(Fraction(p3, u1))}\,\mathrm{{A}}$",
                rf"$P_1={p1}\,\mathrm{{W}}$, $I_1={fmt_frac(Fraction(p1, 2 * u1))}\,\mathrm{{A}}$",
            ],
            misc_codes=(
                "hp_trans_dc_or_causal_order",
                "hp_circuit_series_parallel_eq_err",
                "formula_misapplied",
            ),
            explanation_zh=rf"这里两组纯电阻同时带载，不能直接套用单组电流反比 $I_1/I_2=n_2/n_1$，而必须使用总功率守恒：$U_1 I_1 = U_2 I_2 + U_3 I_3 \implies P_1 = {p2}+{p3} = {p1}\text{{ W}}$，进而得 $I_1 = \frac{{{p1}}}{{{u1}}} = {i1}\text{{ A}}$。",
            explanation_en=rf"With multiple secondaries, conservation of power $P_1 = P_2 + P_3 = {p1}\text{{ W}}$ gives $I_1 = P_1/U_1 = {i1}\text{{ A}}$.",
            steps_zh=(
                r"第1步，确认两个独立副绕组都在供电，不能直接用 $I_1/I_2=n_2/n_1$。",
                r"第2步，分别列出两个负载的功率，核对理想变压器能量收支。",
                rf"第3步，$P_1={p2}+{p3}={p1}\text{{ W}}$，$I_1 = P_1/U_1 = {i1}\text{{ A}}$。",
            ),
        )
    r_load = rng.choice([11, 22])
    i2 = u2 // r_load
    i1 = fmt_frac(Fraction(i2, n1))
    p_in = u2 * i2
    return kc_spec(
        stem_zh=rf"理想变压器原副线圈匝数比 $n_1 : n_2 = {n1} : {n2}$，交流量取有效值，原线圈接在 $U_1 = {u1}\text{{ V}}$ 正弦交流电源上，单副线圈接纯电阻负载 $R = {r_load}\,\Omega$，由功率守恒求副线圈电压 $U_2$、输出电流 $I_2$ 与原线圈输入功率 $P_1$：",
        stem_en=rf"An ideal transformer ($n_1:n_2={n1}:{n2}$) has RMS primary AC $U_1={u1}\text{{ V}}$ and secondary load $R={r_load}\,\Omega$. Secondary $U_2, I_2$ and input power $P_1$:",
        correct_zh=rf"$U_2 = {u2}\text{{ V}}$，$I_2 = {i2}\text{{ A}}$，$P_1 = {p_in}\text{{ W}}$",
        correct_en=rf"$U_2 = {u2}\text{{ V}}$, $I_2 = {i2}\text{{ A}}$, $P_1 = {p_in}\text{{ W}}$",
        distractors_zh=[
            rf"$U_2 = {u1 * n1}\text{{ V}}$，$I_2 = {u1 * n1 // r_load}\text{{ A}}$，$P_1={u1 * u1 * n1 * n1 // r_load}\,\mathrm{{W}}$",
            rf"$U_2 = {u2}\text{{ V}}$，$I_2 = {i2}\text{{ A}}$，$P_1 = {p_in * n1}\text{{ W}}$",
            rf"$U_2={u2}\,\mathrm{{V}}$，$I_2={i1}\,\mathrm{{A}}$，$P_1={fmt_frac(Fraction(p_in, n1))}\,\mathrm{{W}}$",
        ],
        distractors_en=[
            rf"$U_2 = {u1 * n1}\text{{ V}}$, $I_2 = {u1 * n1 // r_load}\text{{ A}}$, $P_1={u1 * u1 * n1 * n1 // r_load}\,\mathrm{{W}}$",
            rf"$U_2 = {u2}\text{{ V}}$, $I_2 = {i2}\text{{ A}}$, $P_1 = {p_in * n1}\text{{ W}}$",
            rf"$U_2={u2}\,\mathrm{{V}}$, $I_2={i1}\,\mathrm{{A}}$, $P_1={fmt_frac(Fraction(p_in, n1))}\,\mathrm{{W}}$",
        ],
        misc_codes=(
            "hp_trans_dc_or_causal_order",
            "hp_circuit_series_parallel_eq_err",
            "hp_faraday_turns_n_drop",
        ),
        explanation_zh=rf"电压比等于匝数比：$U_2 = \frac{{n_2}}{{n_1}}U_1 = {u2}\text{{ V}}$。由欧姆定律 $I_2 = \frac{{U_2}}{{R}} = {i2}\text{{ A}}$。功率守恒得 $P_1 = P_2 = U_2 I_2 = {p_in}\text{{ W}}$。",
        explanation_en=rf"Turns ratio gives $U_2={u2}\text{{ V}}$, load current $I_2={i2}\text{{ A}}$, and power balance $P_1=P_2={p_in}\text{{ W}}$.",
        steps_zh=(
            r"第1步，按同一铁芯上每匝电压相同列出电压比。",
            r"第2步，先在负载两端应用欧姆定律，再比较输入和输出功率。",
            rf"第3步，$U_2={u2}\text{{ V}}$，$I_2={i2}\text{{ A}}$。$P_1 = P_2 = {u2}\times {i2} = {p_in}\text{{ W}}$。",
        ),
    )


def _hp_u12_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        p1 = rng.choice([100, 120, 150])
        end_c = rng.choice([177, 327])
        end_k = end_c + 273
        p2 = p1 * 2 * end_k // 300
        bad = [fmt_frac(Fraction(2 * p1 * end_c, 27)), 2 * p1, fmt_frac(Fraction(p1 * end_k, 600))]
        distractors = [rf"${x}\text{{ kPa}}$" for x in bad]
        solution = (
            rf"初末热力学温度为 $300\text{{ K}}$ 和 ${end_k}\text{{ K}}$。对同一份气体，"
            rf"$p_2=p_1\frac{{V_1}}{{V_2}}\frac{{T_2}}{{T_1}}={p1}\times 2\times\frac{{{end_k}}}{{300}}={p2}\text{{ kPa}}$。"
        )
        return kc_spec(
            stem_zh=(
                rf"近似取 0 ℃ 对应 273 K。一份密闭的理想气体初态绝对压强为 ${p1}\text{{ kPa}}$，"
                rf"体积为 4 L，温度为 27 ℃。压缩后体积为 2 L，温度升至 {end_c} ℃。求末态绝对压强。"
            ),
            stem_en=(
                rf"Take 0 °C as 273 K. A sealed sample of ideal gas starts at ${p1}\text{{ kPa}}$ absolute, "
                rf"4 L and 27 °C. After compression its volume is 2 L and its temperature is {end_c} °C. "
                "Find the final absolute pressure."
            ),
            correct_zh=rf"${p2}\text{{ kPa}}$",
            correct_en=rf"${p2}\text{{ kPa}}$",
            distractors_zh=distractors,
            distractors_en=list(distractors),
            misc_codes=(
                "hp_gas_temp_celsius_vs_kelvin",
                "domain_boundary_omitted",
                "formula_misapplied",
            ),
            explanation_zh=solution,
            explanation_en=(
                rf"The absolute temperatures are 300 K and {end_k} K. At fixed gas amount, "
                rf"$p_2=p_1(V_1/V_2)(T_2/T_1)={p2}\text{{ kPa}}$."
            ),
            steps_zh=(
                "第1步，将两态数据对齐，检查温度比可以用哪一种温标计算。",
                "可以设想先等温压缩到末态体积，再等容升温到末态温度。这个假想过程的两段分别怎样影响压强？",
                "第3步，" + solution,
            ),
        )
    v1 = rng.choice([3, 6, 9, 12])
    v2 = v1 * 4 // 3
    bad = [fmt_frac(Fraction(v1 * 127, 27)), fmt_frac(Fraction(v1 * 3, 4)), v1]
    distractors = [rf"${x}\text{{ L}}$" for x in bad]
    solution = (
        rf"两态热力学温度为 300 K 和 400 K，等压时 $V_1/T_1=V_2/T_2$。"
        rf"所以 $V_2={v1}\times\frac{{400}}{{300}}={v2}\text{{ L}}$。"
    )
    return kc_spec(
        stem_zh=(
            rf"近似取 0 ℃ 对应 273 K。一定质量的理想气体初始体积为 ${v1}\text{{ L}}$，"
            "从 27 ℃ 等压加热到 127 ℃。末态体积是多少？"
        ),
        stem_en=(
            rf"Take 0 °C as 273 K. A fixed mass of ideal gas of initial volume ${v1}\text{{ L}}$ "
            "is heated from 27 °C to 127 °C at constant pressure. Find its final volume."
        ),
        correct_zh=rf"${v2}\text{{ L}}$",
        correct_en=rf"${v2}\text{{ L}}$",
        distractors_zh=distractors,
        distractors_en=list(distractors),
        misc_codes=(
            "hp_gas_temp_celsius_vs_kelvin",
            "formula_misapplied",
            "domain_boundary_omitted",
        ),
        explanation_zh=solution,
        explanation_en=rf"At constant pressure, $V_2=V_1 T_2/T_1={v1}\times 400/300={v2}\text{{ L}}$.",
        steps_zh=(
            "第1步，辨认固定的状态量，并把两个温度读数都换成热力学温度。",
            "第2步，写出两态关系，检查体积随温度变化的方向。",
            "第3步，" + solution,
        ),
    )


def _hp_u12_t08_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    def joules(value: int) -> str:
        number = f"{value:+d}" if value else "0"
        return rf"${number}\text{{ J}}$"

    if unseen:
        heat, work_out = rng.choice(
            [(200, 80), (200, 120), (300, 80), (300, 120), (200, 300), (300, 420)]
        )
        change = heat - work_out
        verb_zh, verb_en = ("增加", "increases") if change > 0 else ("减少", "decreases")
        choices = [joules(work_out), joules(-heat), joules(heat + change)]
        solution = (
            rf"外界对气体做功 $W=\Delta U-Q=({change})-{heat}=-{work_out}\text{{ J}}$。"
            "负号表示气体向外输出功。"
        )
        return kc_spec(
            stem_zh=(
                rf"一定量理想气体膨胀时吸热 ${heat}\text{{ J}}$，内能{verb_zh} ${abs(change)}\text{{ J}}$。"
                "只计热和体积功，外界对气体做功取正。求外界对气体所做的功。"
            ),
            stem_en=(
                rf"A fixed amount of ideal gas absorbs ${heat}\text{{ J}}$ as it expands. Its internal energy "
                rf"{verb_en} by ${abs(change)}\text{{ J}}$. Only heat and volume work are exchanged. "
                "Find the signed work on the gas, positive for work input."
            ),
            correct_zh=joules(-work_out),
            correct_en=joules(-work_out),
            distractors_zh=choices,
            distractors_en=list(choices),
            misc_codes=(
                "hp_thermo_first_law_sign",
                "domain_boundary_omitted",
                "formula_misapplied",
            ),
            explanation_zh=solution,
            explanation_en=rf"Work on the gas is $W=\Delta U-Q=({change})-{heat}=-{work_out}\text{{ J}}$.",
            steps_zh=(
                "第1步，画出热量流向，标出内能变化的方向。",
                "第2步，确认题目问谁对谁做功，并根据能量守恒移项。",
                "第3步，" + solution,
            ),
        )
    work_in, heat_out = rng.choice(
        [
            (200, 80),
            (200, 120),
            (300, 80),
            (300, 120),
            (120, 200),
            (80, 300),
            (200, 200),
            (300, 400),
        ]
    )
    change = work_in - heat_out
    choices = [joules(work_in + heat_out), joules(-work_in - heat_out), joules(-heat_out)]
    solution = rf"外界压缩做功是能量输入，放热是能量输出。$\Delta U=W+Q={work_in}-{heat_out}={change}\text{{ J}}$。"
    return kc_spec(
        stem_zh=(
            rf"外界压缩封闭气体做功 ${work_in}\text{{ J}}$，同时气体放热 ${heat_out}\text{{ J}}$。"
            r"无其他能量交换。以外界对气体做功、气体吸热为正，求内能变化量 $\Delta U$。"
        ),
        stem_en=(
            rf"A closed gas receives ${work_in}\text{{ J}}$ of work during compression and releases "
            rf"${heat_out}\text{{ J}}$ of heat. There is no other energy transfer. "
            r"Take work and heat into the gas as positive. Find $\Delta U$."
        ),
        correct_zh=joules(change),
        correct_en=joules(change),
        distractors_zh=choices,
        distractors_en=list(choices),
        misc_codes=("hp_thermo_first_law_sign", "sign_inversion", "domain_boundary_omitted"),
        explanation_zh=solution,
        explanation_en=rf"Work enters and heat leaves, so $\Delta U=W+Q={work_in}-{heat_out}={change}\text{{ J}}$.",
        steps_zh=(
            "第1步，圈出研究对象，用箭头表示压缩过程中的功传递。",
            "第2步，标出热量的流向，再根据正方向写出各项的代数值。",
            "第3步，" + solution,
        ),
    )


def _hp_u13_t02_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    w0 = rng.choice([2.0, 2.5])
    if unseen:
        photon = w0 + rng.choice([1.5, 2.0, 3.0])
        kinetic = photon - w0
        pairs = (
            (photon + w0, photon + w0),
            (photon, photon),
            (kinetic, 1.6 * kinetic),
        )
        options = [f"{x:.1f} eV，{y:.1f} V" for x, y in pairs]
        result = f"{kinetic:.1f} eV，{kinetic:.1f} V"
        return kc_spec(
            stem_zh=(
                f"一光阴极的逸出功为 {w0:.1f} eV，用光子能量为 {photon:.1f} eV 的单色光照射。"
                r"采用理想单光子模型，忽略接触电势。取 $e=1.6\times10^{-19}\,\mathrm{C}$。"
                "求最大初动能和遏止电压大小，分别以电子伏特和伏特表示。"
            ),
            stem_en=(
                f"Photons of energy {photon:.1f} eV strike a surface of work function {w0:.1f} eV. "
                r"Use the ideal single-photon model with no contact potential and $e=1.6\times10^{-19}\,\mathrm{C}$. "
                "Find the maximum initial kinetic energy in eV and the stopping potential magnitude in V."
            ),
            correct_zh=result,
            correct_en=result.replace("，", ", "),
            distractors_zh=options,
            distractors_en=[x.replace("，", ", ") for x in options],
            misc_codes=("sign_inversion", "hp_photoelectric_hnu_err", "hp_si_base_unit_mix"),
            explanation_zh=(
                rf"$K_{{\max}}=h\nu-W_0={photon:.1f}\,\mathrm{{eV}}-{w0:.1f}\,\mathrm{{eV}}"
                rf"={kinetic:.1f}\,\mathrm{{eV}}$。由 $eU_c=K_{{\max}}$，得 $U_c={kinetic:.1f}\,\mathrm{{V}}$。"
                "若先换成焦耳，元电荷因子在求电压时约去。"
            ),
            explanation_en=(
                rf"$K_{{\max}}=h\nu-W_0={kinetic:.1f}\,\mathrm{{eV}}$. "
                rf"Since $eU_c=K_{{\max}}$, $U_c={kinetic:.1f}\,\mathrm{{V}}$."
            ),
            steps_zh=(
                "第1步，比较单个光子的能量和逸出功，判断是否达到阈值。",
                "第2步，分别列出光电子逸出和受反向电场阻挡的能量关系，核对单位。",
                f"第3步，由光子能量扣除逸出功，再求阻挡电压大小，两项依次为 {result}。",
            ),
        )
    pairs = (
        ("h/e", -w0, "加倍", "doubles"),
        ("h/e", -w0, "不变", "stays constant"),
        ("h", -w0, "加倍", "doubles"),
        ("h/e", w0, "加倍", "doubles"),
    )
    zh = [rf"${slope}$，{z:.1f} V，{trend}" for slope, z, trend, _ in pairs]
    en = [rf"${slope}$, {z:.1f} V, {trend}" for slope, z, _, trend in pairs]
    return kc_spec(
        stem_zh=(
            f"光阴极逸出功 {w0:.1f} eV。用理想单光子模型，忽略接触电势，元电荷大小记作 $e$。"
            "在截止频率以上，以频率（Hz）为横轴、遏止电压大小（V）为纵轴。"
            "另固定频率、照射面积和量子效率，将光强加倍。依次给出图线斜率、外推纵截距和饱和电流的变化。"
        ),
        stem_en=(
            f"A photocathode has a work function of {w0:.1f} eV. Use the ideal single-photon model with "
            "no contact potential and elementary charge magnitude $e$. Plot the stopping potential magnitude "
            "in V against frequency in Hz above threshold. Then double the intensity at fixed frequency, area "
            "and quantum efficiency. Give the slope, extrapolated vertical intercept and saturation current change."
        ),
        correct_zh=zh[0],
        correct_en=en[0],
        distractors_zh=zh[1:],
        distractors_en=en[1:],
        misc_codes=(
            "hp_photoelectric_hnu_err",
            "hp_photoelectric_uc_nu_intercept",
            "sign_inversion",
        ),
        explanation_zh=(
            rf"$eU_c=h\nu-W_0$，斜率为 $h/e$，纵截距为 $-W_0/e=-{w0:.1f}\,\mathrm{{V}}$。"
            "延长线的负截距没有实测电压大小的含义。频率不变时光子到达率加倍，饱和电流也加倍。"
        ),
        explanation_en=(
            rf"$eU_c=h\nu-W_0$ gives slope $h/e$ and extrapolated intercept $-{w0:.1f}\,\mathrm{{V}}$. "
            "At fixed frequency the photon arrival rate doubles, so the saturation current doubles."
        ),
        steps_zh=(
            "第1步，先按纵轴的物理量改写光电效应方程。",
            "第2步，把确定直线形状的因素与决定单位时间光电子数的因素分开。",
            f"第3步，按直线系数、频率为零的外推值和光子到达率的变化，依次得到 {zh[0]}。",
        ),
    )


def _hp_u13_t06_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        # Uranium U-235 + neutron -> Ba-141 + Kr-92 + x*n -> x = 3! Or U-238 alpha decay -> Th-234 + He-4!
        # Let's vary between N-14 + He-4 -> O-17 + H-1 (alpha -> proton) vs Be-9 + He-4 -> C-12 + n!
        case_idx = rng.choice([0, 1])
        if case_idx == 0:
            # 14_7 N + 4_2 He -> 17_8 O + 1_1 H
            return kc_spec(
                stem_zh=r"卢瑟福用 $\alpha$ 粒子（${}^4_2\text{He}$）轰击氮核（${}^{14}_7\text{N}$）的核反应方程为 ${}^{14}_7\text{N} + {}^4_2\text{He} \to {}^{17}_8\text{O} + X$。根据核反应质量数 $A$ 与电荷数 $Z$ 双守恒定律，未知粒子 $X$ 应为：",
                stem_en=r"In ${}^{14}_7\text{N} + {}^4_2\text{He} \to {}^{17}_8\text{O} + X$, use mass number $A$ and charge number $Z$ conservation to identify $X$:",
                correct_zh=r"质子 ${}^1_1\text{H}$",
                correct_en=r"Proton ${}^1_1\text{H}$",
                distractors_zh=[
                    r"中子 ${}^1_0\text{n}$",
                    r"正电子 ${}^0_{+1}\text{e}$",
                    r"电子 ${}^0_{-1}\text{e}$",
                ],
                distractors_en=[
                    r"Neutron ${}^1_0\text{n}$",
                    r"Positron ${}^0_{+1}\text{e}$",
                    r"Electron ${}^0_{-1}\text{e}$",
                ],
                misc_codes=(
                    "hp_nuclear_az_conserv_err",
                    "hp_nuclear_ray_particle_err",
                    "formula_misapplied",
                ),
                explanation_zh=r"核反应方程遵循质量数 $A$ 和电荷数 $Z$ 双守恒：$A_X = (14 + 4) - 17 = 1$，$Z_X = (7 + 2) - 8 = 1$，故 $X$ 为质子 ${}^1_1\text{H}$。",
                explanation_en=r"Conservation of $A$ ($14+4-17=1$) and $Z$ ($7+2-8=1$) identifies proton ${}^1_1\text{H}$.",
                steps_zh=(
                    r"第1步，把反应前后各粒子的质量数与电荷数分成两行。",
                    r"第2步，在每一行中用初态总数扣去已知产物，注意电荷的符号。",
                    r"第3步，$A_X=14+4-17=1$，$Z_X=7+2-8=1$，故为质子 ${}^1_1\text{H}$。",
                ),
            )
        return kc_spec(
            stem_zh=r"查德威克用 $\alpha$ 粒子（${}^4_2\text{He}$）轰击铍核（${}^9_4\text{Be}$）的核反应方程为 ${}^9_4\text{Be} + {}^4_2\text{He} \to {}^{12}_6\text{C} + X$。利用 $A, Z$ 双守恒确定未知粒子 $X$：",
            stem_en=r"In ${}^9_4\text{Be} + {}^4_2\text{He} \to {}^{12}_6\text{C} + X$, use $A$ and $Z$ conservation to identify $X$:",
            correct_zh=r"中子 ${}^1_0\text{n}$",
            correct_en=r"Neutron ${}^1_0\text{n}$",
            distractors_zh=[
                r"质子 ${}^1_1\text{H}$",
                r"电子 ${}^0_{-1}\text{e}$",
                r"$\gamma$ 光子",
            ],
            distractors_en=[
                r"Proton ${}^1_1\text{H}$",
                r"Electron ${}^0_{-1}\text{e}$",
                r"Gamma photon",
            ],
            misc_codes=(
                "hp_nuclear_az_conserv_err",
                "hp_nuclear_ray_particle_err",
                "formula_misapplied",
            ),
            explanation_zh=r"质量数守恒：$A_X = 9 + 4 - 12 = 1$；电荷数守恒：$Z_X = 4 + 2 - 6 = 0$，故 $X$ 为不带电的中子 ${}^1_0\text{n}$。",
            explanation_en=r"$A = 9+4-12 = 1$ and $Z = 4+2-6 = 0$ yield neutron ${}^1_0\text{n}$.",
            steps_zh=(
                r"第1步，写出铍核、氦核和碳核的核子数以及核电荷数。",
                r"第2步，两种计数分开核对。只看电性是否足以区分所有中性粒子？",
                r"第3步，$A_X=9+4-12=1$，$Z_X=4+2-6=0$，故为中子 ${}^1_0\text{n}$。",
            ),
        )
    # Radioactive decay: U-238 -> Pb-206: alpha count = (238-206)/4 = 8; beta count = 8*2 - (92 - 82) = 6!
    # Or Th-232 -> Pb-208: alpha = (232-208)/4 = 6; beta = 6*2 - (90 - 82) = 4!
    parent_s, da_p, dz_p, dau_s, da_d, dz_d, n_alpha, n_beta = rng.choice(
        [
            (r"{}^{238}_{92}\text{U}", 238, 92, r"{}^{206}_{82}\text{Pb}", 206, 82, 8, 6),
            (r"{}^{232}_{90}\text{Th}", 232, 90, r"{}^{208}_{82}\text{Pb}", 208, 82, 6, 4),
        ]
    )
    return kc_spec(
        stem_zh=rf"放射性母核 ${parent_s}$ 经一系列衰变（只计 α、β⁻ 衰变）后变成稳定的子核 ${dau_s}$，根据核反应方程质量数 $A$、电荷数 $Z$ 双守恒定律，该过程中发生 $\alpha$ 衰变（${{}}^4_2\text{{He}}$）与 $\beta^-$ 衰变（${{}}^0_{{-1}}\text{{e}}$）的次数分别为：",
        stem_en=rf"Parent nucleus ${parent_s}$ decays to ${dau_s}$. Counting only $\alpha$ and $\beta^-$ decays and using conservation of $A$ and $Z$, how many $\alpha$ and $\beta^-$ decays occur?",
        correct_zh=rf"${n_alpha}$ 次 $\alpha$ 衰变、${n_beta}$ 次 $\beta^-$ 衰变",
        correct_en=rf"${n_alpha}$ $\alpha$ decays, ${n_beta}$ $\beta^-$ decays",
        distractors_zh=[
            rf"${n_alpha}$ 次 $\alpha$ 衰变、${dz_p - dz_d}$ 次 $\beta^-$ 衰变",
            rf"${n_beta}$ 次 $\alpha$ 衰变、${n_alpha}$ 次 $\beta^-$ 衰变",
            rf"${(da_p - da_d) // 2}$ 次 $\alpha$ 衰变、${n_beta}$ 次 $\beta^-$ 衰变",
        ],
        distractors_en=[
            rf"${n_alpha}$ $\alpha$ decays, ${dz_p - dz_d}$ $\beta^-$ decays",
            rf"${n_beta}$ $\alpha$ decays, ${n_alpha}$ $\beta^-$ decays",
            rf"${(da_p - da_d) // 2}$ $\alpha$ decays, ${n_beta}$ $\beta^-$ decays",
        ],
        misc_codes=(
            "hp_nuclear_az_conserv_err",
            "hp_nuclear_ray_particle_err",
            "formula_misapplied",
        ),
        explanation_zh=rf"先由 $\beta^-$ 衰变质量数不变定 $\alpha$ 衰变次数：$n_\alpha = \frac{{{da_p} - {da_d}}}{{4}} = {n_alpha}$；再由电荷数守恒列 ${dz_p} = {dz_d} + 2\times {n_alpha} - n_\beta \implies n_\beta = {n_beta}$。",
        explanation_en=rf"Since $\beta^-$ preserves $A$, $n_\alpha = ({da_p}-{da_d})/4 = {n_alpha}$; charge balance ${dz_p} = {dz_d} + 2({n_alpha}) - n_\beta$ gives $n_\beta = {n_beta}$.",
        steps_zh=(
            "比较母核和子核的质量数。两类衰变各会使质量数改变多少？",
            "用符号表示两类衰变的次数。列出电荷数守恒式，注意电子电荷数的符号。",
            rf"第3步，$n_\alpha=({da_p}-{da_d})/4={n_alpha}$，$n_\beta={dz_d}+2\times{n_alpha}-{dz_p}={n_beta}$。",
        ),
    )


TEMPLATES.update(
    {
        "h_phys.u01.t01.s3": _hp_u01_t01_s3,
        "h_phys.u01.t07.s2": _hp_u01_t07_s2,
        "h_phys.u01.t09.s1": _hp_u01_t09_s1,
        "h_phys.u02.t04.s2": _hp_u02_t04_s2,
        "h_phys.u02.t08.s2": _hp_u02_t08_s2,
        "h_phys.u02.t08.s3": _hp_u02_t08_s3,
        "h_phys.u03.t01.s1": _hp_u03_t01_s1,
        "h_phys.u03.t02.s1": _hp_u03_t02_s1,
        "h_phys.u03.t02.s4": _hp_u03_t02_s4,
        "h_phys.u03.t03.s2": _hp_u03_t03_s2,
        "h_phys.u03.t04.s1": _hp_u03_t04_s1,
        "h_phys.u03.t04.s3": _hp_u03_t04_s3,
        "h_phys.u03.t05.s2": _hp_u03_t05_s2,
        "h_phys.u03.t06.s1": _hp_u03_t06_s1,
        "h_phys.u03.t06.s2": _hp_u03_t06_s2,
        "h_phys.u03.t07.s2": _hp_u03_t07_s2,
        "h_phys.u03.t08.s2": _hp_u03_t08_s2,
        "h_phys.u03.t08.s3": _hp_u03_t08_s3,
        "h_phys.u03.t09.s2": _hp_u03_t09_s2,
        "h_phys.u03.t09.s4": _hp_u03_t09_s4,
        "h_phys.u03.t10.s2": _hp_u03_t10_s2,
        "h_phys.u03.t10.s4": _hp_u03_t10_s4,
        "h_phys.u04.t03.s2": _hp_u04_t03_s2,
        "h_phys.u04.t05.s1": _hp_u04_t05_s1,
        "h_phys.u04.t10.s2": _hp_u04_t10_s2,
        "h_phys.u05.t01.s2": _hp_u05_t01_s2,
        "h_phys.u05.t04.s2": _hp_u05_t04_s2,
        "h_phys.u05.t05.s1": _hp_u05_t05_s1,
        "h_phys.u06.t02.s2": _hp_u06_t02_s2,
        "h_phys.u06.t04.s2": _hp_u06_t04_s2,
        "h_phys.u06.t07.s2": _hp_u06_t07_s2,
        "h_phys.u07.t02.s2": _hp_u07_t02_s2,
        "h_phys.u07.t08.s2": _hp_u07_t08_s2,
        "h_phys.u07.t10.s1": _hp_u07_t10_s1,
        "h_phys.u08.t02.s2": _hp_u08_t02_s2,
        "h_phys.u08.t04.s2": _hp_u08_t04_s2,
        "h_phys.u09.t05.s2": _hp_u09_t05_s2,
        "h_phys.u09.t08.s1": _hp_u09_t08_s1,
        "h_phys.u10.t02.s2": _hp_u10_t02_s2,
        "h_phys.u10.t09.s2": _hp_u10_t09_s2,
        "h_phys.u10.t10.s2": _hp_u10_t10_s2,
        "h_phys.u11.t02.s1": _hp_u11_t02_s1,
        "h_phys.u11.t05.s2": _hp_u11_t05_s2,
        "h_phys.u12.t04.s2": _hp_u12_t04_s2,
        "h_phys.u12.t08.s1": _hp_u12_t08_s1,
        "h_phys.u13.t02.s1": _hp_u13_t02_s1,
        "h_phys.u13.t06.s2": _hp_u13_t06_s2,
    }
)
