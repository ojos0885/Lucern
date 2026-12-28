"""Per-KC parameterized STEM templates for ``j_phys``."""

from __future__ import annotations

from fractions import Fraction
import random

from . import KcSpecFn, KcTemplateSpec, fmt_frac, kc_spec


def _jp_m1_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        solution_zh = (
            "看同一秒。甲艇向南前进 8 米，乙艇相对甲艇向北退 3 米，所以乙艇对岸仍向南前进 5 米。"
        )
        return kc_spec(
            stem_zh="甲艇相对河岸以每秒 8 米向南航行。甲艇上的同学看到乙艇沿河道每秒向北退 3 米。以河岸为参照物，乙艇怎样运动？",
            stem_en="Boat A moves south at 8 m/s relative to the shore. A sees B moving north at 3 m/s. How does B move relative to the shore?",
            correct_zh="向南，每秒 5 米",
            correct_en="South at 5 m/s",
            distractors_zh=["向北，每秒 3 米", "向南，每秒 11 米", "向北，每秒 5 米"],
            distractors_en=["North at 3 m/s", "South at 11 m/s", "North at 5 m/s"],
            explanation_zh=solution_zh,
            explanation_en="In one second A travels 8 m south and B falls 3 m behind A. Relative to shore B travels 5 m south.",
            misc_codes=("jp_rel_motion_ref_swap", "jp_rel_motion_same_dir_err", "sign_inversion"),
            steps_zh=(
                "第1步，在岸上标出一秒内甲艇的位置变化。",
                "第2步，先假定两艇起点并排，再标出这一秒内乙艇相对甲艇的位置变化。",
                "第3步，回到河岸，读出乙艇的方向与一秒内走过的距离。" + solution_zh,
            ),
        )
    solution_zh = "甲、乙同向东行，甲乘客以甲车为参照物看到乙向西退，说明甲相对地面比乙更快。"
    return kc_spec(
        stem_zh="两列高铁甲、乙并排向正东高速行驶，若甲车乘客观察到乙车在向西“后退”，以地面为参照物则：",
        stem_en="Trains A and B both travel east. A passenger on A sees B moving backward (west). Relative to the ground:",
        correct_zh="甲车的行驶速度大于乙车的行驶速度",
        correct_en="Train A is moving faster than Train B",
        distractors_zh=[
            "乙车的行驶速度大于甲车的行驶速度",
            "乙车实际正在向正西方向倒车行驶",
            "甲、乙两车的速度大小完全相等",
        ],
        distractors_en=[
            "Train B is moving faster than Train A",
            "Train B is actually reversing westward",
            "Both trains have identical speeds",
        ],
        explanation_zh=solution_zh,
        explanation_en="Moving east together, seeing B recede westward means A outpaces B.",
        misc_codes=(
            "jp_rel_motion_same_dir_err",
            "jp_rel_motion_ref_swap",
            "domain_boundary_omitted",
        ),
        steps_zh=(
            "第1步，以地面为参照物，标出两车行进方向。",
            "第2步，比较相同时间内两车前进的距离。",
            "第3步，用乙车相对甲车的位置变化检验判断。" + solution_zh,
        ),
    )


def _jp_m1_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    v_ms = rng.choice([5, 10, 15, 20, 25])
    v_kmh = round(v_ms * 3.6)
    if unseen:
        solution_zh = f"由 $1\\text{{ m/s}} = 3.6\\text{{ km/h}}$ 得 ${v_ms} \\times 3.6 = {v_kmh}\\text{{ km/h}}$。"
        return kc_spec(
            stem_zh=f"某汽车的行驶速度为 ${v_ms}\\text{{ m/s}}$，将其换算为 $\\text{{km/h}}$ 应为：",
            stem_en=f"Convert a speed of ${v_ms}\\text{{ m/s}}$ to $\\text{{km/h}}$:",
            correct_zh=f"${v_kmh}\\text{{ km/h}}$",
            correct_en=f"${v_kmh}\\text{{ km/h}}$",
            distractors_zh=[
                f"${round(v_ms / 3.6, 2):g}\\text{{ km/h}}$",
                f"${v_ms * 10}\\text{{ km/h}}$",
                f"${v_ms * 60}\\text{{ km/h}}$",
            ],
            distractors_en=[
                f"${round(v_ms / 3.6, 2):g}\\text{{ km/h}}$",
                f"${v_ms * 10}\\text{{ km/h}}$",
                f"${v_ms * 60}\\text{{ km/h}}$",
            ],
            explanation_zh=solution_zh,
            explanation_en=f"Multiply m/s by 3.6: ${v_ms} \\times 3.6 = {v_kmh}\\text{{ km/h}}$.",
            misc_codes=(
                "jp_speed_unit_unconverted",
                "jp_si_area_vol_unit_err",
                "formula_misapplied",
            ),
            steps_zh=(
                "第1步，先算一小时按该速率可行多少米。",
                "第2步，把米换成千米。",
                "第3步，反向换算，检查是否回到原数值。" + solution_zh,
            ),
        )
    solution_zh = f"因为 $1\\text{{ m/s}} = 3.6\\text{{ km/h}}$，所以 ${v_kmh} \\div 3.6 = {v_ms}\\text{{ m/s}}$。"
    return kc_spec(
        stem_zh=f"一辆列车以 ${v_kmh}\\text{{ km/h}}$ 的速度匀速行驶，换算成国际单位制中的 $\\text{{m/s}}$ 等于：",
        stem_en=f"A train travels at ${v_kmh}\\text{{ km/h}}$. Convert this speed to $\\text{{m/s}}$:",
        correct_zh=f"${v_ms}\\text{{ m/s}}$",
        correct_en=f"${v_ms}\\text{{ m/s}}$",
        distractors_zh=[
            f"${v_kmh * 3.6:g}\\text{{ m/s}}$",
            f"${v_kmh}\\text{{ m/s}}$",
            f"${v_ms * 2}\\text{{ m/s}}$",
        ],
        distractors_en=[
            f"${v_kmh * 3.6:g}\\text{{ m/s}}$",
            f"${v_kmh}\\text{{ m/s}}$",
            f"${v_ms * 2}\\text{{ m/s}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"Since $1\\text{{ m/s}} = 3.6\\text{{ km/h}}$, ${v_kmh} / 3.6 = {v_ms}\\text{{ m/s}}$.",
        misc_codes=("formula_misapplied", "jp_speed_unit_unconverted", "jp_si_area_vol_unit_err"),
        steps_zh=(
            "第1步，把一千米写成米。",
            "第2步，把一小时写成秒。",
            "第3步，用相同路程除以相同时长，再检查单位。" + solution_zh,
        ),
    )


def _jp_m1_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    v1, v2 = rng.choice([(4, 6), (3, 6), (6, 10), (6, 12)])
    if unseen:
        # Equal TIME halves: average speed is arithmetic mean (v1+v2)/2, contrasting equal DISTANCE harmonic mean!
        arith = Fraction(v1 + v2, 2)
        harm = Fraction(2 * v1 * v2, v1 + v2)
        solution_zh = f"两段时间均为 $t$，总路程 $s = {v1}t + {v2}t$，总时间 $2t$，故平均速度 $\\bar{{v}} = \\frac{{{v1}+{v2}}}{{2}} = {fmt_frac(arith)}\\text{{ m/s}}$。"
        return kc_spec(
            stem_zh=f"某汽车在平直公路上行驶，前一半时间的平均速度为 ${v1}\\text{{ m/s}}$，后一半时间的平均速度为 ${v2}\\text{{ m/s}}$，则全程平均速度为：",
            stem_en=f"A car travels at ${v1}\\text{{ m/s}}$ for the first half of time and ${v2}\\text{{ m/s}}$ for the second half of time. Average speed:",
            correct_zh=f"${fmt_frac(arith)}\\text{{ m/s}}$",
            correct_en=f"${fmt_frac(arith)}\\text{{ m/s}}$",
            distractors_zh=[
                f"${fmt_frac(harm)}\\text{{ m/s}}$",
                f"${v1 + v2}\\text{{ m/s}}$",
                f"${v2}\\text{{ m/s}}$",
            ],
            distractors_en=[
                f"${fmt_frac(harm)}\\text{{ m/s}}$",
                f"${v1 + v2}\\text{{ m/s}}$",
                f"${v2}\\text{{ m/s}}$",
            ],
            explanation_zh=solution_zh,
            explanation_en=f"With equal time halves $t$, $\\bar{{v}} = ({v1}t+{v2}t)/(2t) = {fmt_frac(arith)}\\text{{ m/s}}$.",
            misc_codes=("jp_avg_speed_arith_mean", "formula_misapplied", "domain_boundary_omitted"),
            steps_zh=(
                "第1步，给两段相等的时间标上同一符号。",
                "第2步，用各段平均速度乘各段时间求路程。",
                "第3步，用总路程除以总时间，再和等路程的情况比较。" + solution_zh,
            ),
        )
    avg = Fraction(2 * v1 * v2, v1 + v2)
    solution_zh = f"平均速度等于总路程除以总时间：$\\bar{{v}} = \\frac{{2s}}{{s/{v1}+s/{v2}}} = \\frac{{2\\cdot {v1}\\cdot {v2}}}{{{v1}+{v2}}} = {fmt_frac(avg)}\\text{{ m/s}}$。"
    return kc_spec(
        stem_zh=f"小车前半段路程速度为 ${v1}\\text{{ m/s}}$，后半段路程速度为 ${v2}\\text{{ m/s}}$，则全程平均速度为：",
        stem_en=f"A cart covers the first half of distance at ${v1}\\text{{ m/s}}$ and the second half at ${v2}\\text{{ m/s}}$. Overall average speed:",
        correct_zh=f"${fmt_frac(avg)}\\text{{ m/s}}$",
        correct_en=f"${fmt_frac(avg)}\\text{{ m/s}}$",
        distractors_zh=[
            f"${fmt_frac(Fraction(v1 + v2, 2))}\\text{{ m/s}}$",
            f"${v1 + v2}\\text{{ m/s}}$",
            f"${abs(v2 - v1)}\\text{{ m/s}}$",
        ],
        distractors_en=[
            f"${fmt_frac(Fraction(v1 + v2, 2))}\\text{{ m/s}}$",
            f"${v1 + v2}\\text{{ m/s}}$",
            f"${abs(v2 - v1)}\\text{{ m/s}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"Total distance divided by total time gives harmonic mean $\\frac{{2({v1})({v2})}}{{{v1}+{v2}}} = {fmt_frac(avg)}\\text{{ m/s}}$.",
        misc_codes=("jp_avg_speed_arith_mean", "formula_misapplied", "domain_boundary_omitted"),
        steps_zh=(
            "第1步，将前后两段路程设为同一个长度。",
            "第2步，分别求出两段所用的时间。",
            "第3步，用路程之和除以时间之和。" + solution_zh,
        ),
    )


def _jp_m1_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    freq = rng.choice([256, 440, 512])
    if unseen:
        solution_zh = (
            "记录显示主要频率增大，听到的音调升高。仅凭这一项记录不能判断响度和音色的变化。"
        )
        return kc_spec(
            stem_zh=f"观察向瓶中加水的实验记录，随着液面升高，瓶内空气共鸣声的主要频率由 ${freq}\\text{{ Hz}}$ 逐渐升高，只依据这项频率记录，最有把握得出的结论是：",
            stem_en=f"As water fills a bottle, the main resonance frequency of the air increases from ${freq}\\text{{ Hz}}$. What follows from this frequency measurement alone?",
            correct_zh="音调变高",
            correct_en="Pitch rises",
            distractors_zh=["响度变大", "音色改变", "声速加快"],
            distractors_en=["Loudness increases", "Timbre changes", "Sound speed increases"],
            explanation_zh=solution_zh,
            explanation_en="The measured frequency increases, raising the pitch. It does not establish a change in loudness or timbre.",
            misc_codes=(
                "jp_sound_pitch_loud_mix",
                "jp_ctrl_var_uncontrolled",
                "domain_boundary_omitted",
            ),
            steps_zh=(
                "第1步，找出题干中实际测得的量。",
                "第2步，区分每秒振动次数与振动幅度。",
                "第3步，只选择由测量直接支持的判断。" + solution_zh,
            ),
        )
    solution_zh = f"其他条件相同时，振幅越大，响度越大，频率（${freq}\\text{{ Hz}}$）决定音调；用力敲增大振幅故响度变大而音调不变。"
    return kc_spec(
        stem_zh=f"某音叉振动频率为 ${freq}\\text{{ Hz}}$，若用更大的力敲击同一音叉（频率不变、振幅增大），在同一位置比较，其他条件不变，怎样判断声音的变化？",
        stem_en=f"A ${freq}\\text{{ Hz}}$ tuning fork is struck harder (same frequency, larger amplitude). At the same listening position with other conditions fixed, what changes?",
        correct_zh="响度变大，音调不变",
        correct_en="Loudness increases, pitch stays unchanged",
        distractors_zh=["音调变高，响度不变", "音色改变，音调升高", "响度与音调同时增大"],
        distractors_en=[
            "Pitch increases, loudness stays unchanged",
            "Timbre changes and pitch rises",
            "Both loudness and pitch increase",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"With other conditions fixed, a larger amplitude increases loudness. Frequency (${freq}\\text{{ Hz}}$) controls pitch.",
        misc_codes=(
            "jp_sound_pitch_loud_mix",
            "domain_boundary_omitted",
            "jp_ctrl_var_uncontrolled",
        ),
        steps_zh=(
            "第1步，在同一观察位置比较两次敲击。",
            "第2步，用频率变化判断音调。",
            "第3步，比较振动幅度，再判断响度的变化。" + solution_zh,
        ),
    )


def _jp_m1_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    inc = rng.choice([20, 25, 35, 40])
    ang_between = 2 * inc
    if unseen:
        solution_zh = f"入射角等于反射角 $= {ang_between}^\\circ / 2 = {inc}^\\circ$，故反射光线与镜面夹角为 $90^\\circ - {inc}^\\circ = {90 - inc}^\\circ$。"
        return kc_spec(
            stem_zh=f"平面镜反射实验中，测得反射光线与入射光线的夹角为 ${ang_between}^\\circ$，则反射光线与镜面之间的夹角为：",
            stem_en=f"The angle between incident and reflected rays is ${ang_between}^\\circ$. Find the angle between the reflected ray and the mirror surface:",
            correct_zh=f"${90 - inc}^\\circ$",
            correct_en=f"${90 - inc}^\\circ$",
            distractors_zh=[
                f"${inc}^\\circ$",
                f"${ang_between}^\\circ$",
                f"${90 - ang_between}^\\circ$",
            ],
            distractors_en=[
                f"${inc}^\\circ$",
                f"${ang_between}^\\circ$",
                f"${90 - ang_between}^\\circ$",
            ],
            explanation_zh=solution_zh,
            explanation_en=f"Angle of reflection is ${inc}^\\circ$, so angle to mirror surface is $90^\\circ - {inc}^\\circ = {90 - inc}^\\circ$.",
            misc_codes=(
                "jp_reflect_causal_order_err",
                "jp_light_angle_surface_err",
                "formula_misapplied",
            ),
            steps_zh=(
                "第1步，在反射点过镜面作垂线。",
                "第2步，用两条光线的夹角求反射角。",
                "第3步，注意题目要的是与镜面的夹角。" + solution_zh,
            ),
        )
    solution_zh = f"入射角是入射光线与法线的夹角，即 $90^\\circ - {90 - inc}^\\circ = {inc}^\\circ$；反射角等于入射角，故总夹角为 $2\\times {inc}^\\circ = {ang_between}^\\circ$。"
    return kc_spec(
        stem_zh=f"一束光线与平面镜镜面成 ${90 - inc}^\\circ$ 角射向镜面，则反射光线与入射光线之间的夹角为：",
        stem_en=f"A light ray strikes a plane mirror at ${90 - inc}^\\circ$ to the mirror surface. What is the angle between incident and reflected rays?",
        correct_zh=f"${ang_between}^\\circ$",
        correct_en=f"${ang_between}^\\circ$",
        distractors_zh=[f"${inc}^\\circ$", f"${90 - inc}^\\circ$", f"${2 * (90 - inc)}^\\circ$"],
        distractors_en=[f"${inc}^\\circ$", f"${90 - inc}^\\circ$", f"${2 * (90 - inc)}^\\circ$"],
        explanation_zh=solution_zh,
        explanation_en=f"Angle of incidence (to the normal) is $90^\\circ - {90 - inc}^\\circ = {inc}^\\circ$; total angle is $2({inc}^\\circ) = {ang_between}^\\circ$.",
        misc_codes=(
            "formula_misapplied",
            "jp_light_angle_surface_err",
            "jp_reflect_causal_order_err",
        ),
        steps_zh=(
            "第1步，过入射点作出镜面的法线。",
            "第2步，把题给的夹角换成入射角。",
            "第3步，按反射定律画出反射线，求两条光线间的夹角。" + solution_zh,
        ),
    )


def _jp_m1_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    f = rng.choice([10, 12, 15])
    if unseen:
        u = 2 * f + rng.choice([4, 6, 8])
        solution_zh = f"物距 $u = {u}\\text{{ cm}} > 2f = {2 * f}\\text{{ cm}}$，成倒立、缩小的实像（照相机原理）。"
        return kc_spec(
            stem_zh=f"用焦距为 $f = {f}\\text{{ cm}}$ 的凸透镜照相，景物距透镜 $u = {u}\\text{{ cm}}$，则在底片（光屏）上所成的像及其适用区间是：",
            stem_en=f"A convex lens ($f={f}\\text{{ cm}}$) photographs an object at $u={u}\\text{{ cm}}$. Choose the image type and its object-distance range:",
            correct_zh="倒立、缩小的实像（$u > 2f$）",
            correct_en="Inverted, diminished real image ($u > 2f$)",
            distractors_zh=[
                "倒立、放大的实像（$f < u < 2f$）",
                "正立、放大的虚像（$u < f$）",
                "倒立、等大的实像（$u = 2f$）",
            ],
            distractors_en=[
                "Inverted, magnified real image (f < u < 2f)",
                "Upright, magnified virtual image (u < f)",
                "Inverted, same-size real image (u = 2f)",
            ],
            explanation_zh=solution_zh,
            explanation_en=f"Since $u = {u} > 2f = {2 * f}$, the image is inverted, diminished, and real.",
            misc_codes=(
                "jp_convex_lens_focal_err",
                "domain_boundary_omitted",
                "jp_plane_mirror_size_err",
            ),
            steps_zh=(
                "第1步，先算两倍焦距。",
                "第2步，比较景物到透镜的距离与两倍焦距。",
                "第3步，用照相机中能在底片上成像的情形核对。" + solution_zh,
            ),
        )
    u = int(1.5 * f) if f % 2 == 0 else f + 5
    solution_zh = (
        f"因 $f < u < 2f$（即 ${f} < {u} < {2 * f}$），凸透镜成倒立、放大的实像（投影仪原理）。"
    )
    return kc_spec(
        stem_zh=f"焦距为 $f = {f}\\text{{ cm}}$ 的凸透镜，将烛焰放在距透镜 $u = {u}\\text{{ cm}}$ 处，在光屏上成：",
        stem_en=f"An object is placed at $u = {u}\\text{{ cm}}$ from a convex lens of focal length $f = {f}\\text{{ cm}}$. The image formed is:",
        correct_zh="倒立、放大的实像",
        correct_en="Inverted, magnified real image",
        distractors_zh=["倒立、缩小的实像", "正立、放大的虚像", "倒立、等大的实像"],
        distractors_en=[
            "Inverted, diminished real image",
            "Upright, magnified virtual image",
            "Inverted, same-size real image",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"Since $f < u < 2f$ (${f} < {u} < {2 * f}$), the convex lens forms an inverted, magnified real image.",
        misc_codes=(
            "jp_convex_lens_focal_err",
            "domain_boundary_omitted",
            "jp_plane_mirror_size_err",
        ),
        steps_zh=(
            "第1步，标出焦点和两倍焦距的位置。",
            "第2步，判断烛焰所在的物距范围。",
            "第3步，结合能否在光屏上看清图像，核对正倒和大小。" + solution_zh,
        ),
    )


def _jp_m2_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    t_c = rng.choice([25, 37, 60])
    if unseen:
        t_body = rng.choice([36.8, 37.5, 38.2])
        solution_zh = "这种体温计玻璃泡上方的缩口能阻止液柱自行退回。未甩时原示数 $38.5^\\circ\\text{C}$ 高于被测体温则保持 $38.5^\\circ\\text{C}$，可取出读数，但该示数不能代表这次体温。"
        return kc_spec(
            stem_zh=f"根据一支带缩口的传统玻璃体温计的模拟记录，该体温计（分度值 $0.1^\\circ\\text{{C}}$）测量前未甩，直接测一位实际体温为 ${t_body:.1f}^\\circ\\text{{C}}$ 的同学，若原示数为 $38.5^\\circ\\text{{C}}$，则测后示数及可否离开人体读数分别是：",
            stem_en=f"In a simulation, an unshaken glass clinical thermometer with a constriction and 0.1°C divisions reading $38.5^\\circ\\text{{C}}$ measures a ${t_body:.1f}^\\circ\\text{{C}}$ body temperature. Final reading and whether it can be removed:",
            correct_zh="示数仍为 $38.5^\\circ\\text{C}$；体温计因有缩口可以离开人体读数",
            correct_en="Still reads 38.5°C; constriction allows reading after removal",
            distractors_zh=[
                f"示数降为 ${t_body:.1f}^\\circ\\text{{C}}$；不可以离开人体读数",
                "示数升为 $39.0^\\circ\\text{C}$；不能取出读数",
                f"示数降为 ${t_body:.1f}^\\circ\\text{{C}}$；可以取出读数",
            ],
            distractors_en=[
                f"Drops to {t_body:.1f}°C, read in place only",
                "Rises to 39.0°C, read in place only",
                f"Drops to {t_body:.1f}°C, can be read after removal",
            ],
            explanation_zh=solution_zh,
            explanation_en="The constriction prevents mercury from falling back automatically, so the higher reading 38.5°C remains after removal and does not represent this measurement.",
            misc_codes=(
                "jp_thermo_contact_constriction_err",
                "jp_reading_parallax_div_err",
                "domain_boundary_omitted",
            ),
            steps_zh=(
                "第1步，找到上一次留下的示数。",
                "第2步，比较体温与原示数，再考虑缩口对液柱的影响。",
                "第3步，把能否取出读数与读数能否代表本次体温分开判断。" + solution_zh,
            ),
        )
    solution_zh = "实验室温度计玻璃泡应留在被测液中，示数稳定后平视液柱顶端。标准大气压下，纯水与冰共存时的平衡温度约为 $0^\\circ\\text{C}$，纯水沸点约为 $100^\\circ\\text{C}$。"
    return kc_spec(
        stem_zh=f"用普通实验室液体温度计测量液体的温度，当前示数为 ${t_c}^\\circ\\text{{C}}$。关于它的原理和读数，哪项正确？",
        stem_en=f"For an ordinary laboratory liquid-in-glass thermometer immersed in a liquid and reading ${t_c}^\\circ\\text{{C}}$, which rule is physically accurate?",
        correct_zh="利用测温液体的热胀冷缩性质，读数时视线应与液柱上表面相平",
        correct_en="It relies on liquid thermal expansion; read with eye level at the meniscus",
        distractors_zh=[
            "读数时必须将温度计玻璃泡迅速取出被测液体",
            "视线应斜向下看液柱顶端以免挡住刻度",
            "在标准大气压下，纯水和冰共存达到平衡时的温度约为 $100^\\circ\\text{C}$",
        ],
        distractors_en=[
            "Remove the bulb from the liquid before reading",
            "Read from above the meniscus to avoid blocking the scale",
            "Pure ice and water in equilibrium at 1 atm are at about $100^\\circ\\text{C}$",
        ],
        explanation_zh=solution_zh,
        explanation_en="Keep the bulb immersed and read at eye level once stable. At 1 atm, the ice point and boiling point of pure water are about 0°C and 100°C.",
        misc_codes=(
            "jp_thermo_contact_constriction_err",
            "jp_reading_parallax_div_err",
            "jp_boil_pressure_temp_mix",
        ),
        steps_zh=(
            "第1步，先确认这是测液温的普通实验室温度计。",
            "第2步，考虑玻璃泡离开液体后温度能否保持。",
            "第3步，比较视线位置和两处常用的参考温度。" + solution_zh,
        ),
    )


def _jp_m2_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        case = rng.choice(
            [
                (
                    "冬天室外湿衣服结冰后变硬",
                    "凝固，放热",
                    "Water in wet clothes forming ice outdoors",
                    "Freezing, exothermic",
                ),
                (
                    "夏天从冰箱拿出的密封饮料瓶原本干燥的外壁冒“汗”",
                    "液化，放热",
                    "Water drops appearing outside a sealed, initially dry, cold bottle",
                    "Condensation, exothermic",
                ),
                (
                    "衣柜里的樟脑丸过几个月变小消失，未出现液体",
                    "升华，吸热",
                    "Camphor mothballs shrinking over months without forming liquid",
                    "Sublimation, endothermic",
                ),
            ]
        )
        corr_zh, corr_en = case[1], case[3]
        changes = {
            "凝固，放热": (
                "水由液态变成固态",
                "Liquid water becomes solid",
                "熔化，吸热",
                "Melting, endothermic",
                "液化，放热",
                "Condensation, exothermic",
            ),
            "液化，放热": (
                "周围空气中的水蒸气在冷瓶壁上变成小水滴",
                "Water vapor from the air becomes liquid on the cold bottle",
                "汽化，吸热",
                "Vaporization, endothermic",
                "凝固，放热",
                "Freezing, exothermic",
            ),
            "升华，吸热": (
                "固体没有先变成液体就直接变成气体",
                "The solid turns directly into gas",
                "凝华，放热",
                "Deposition, exothermic",
                "熔化，吸热",
                "Melting, endothermic",
            ),
        }
        why, why_en, reverse, reverse_en, other, other_en = changes[corr_zh]
        heat = "放热" if corr_zh.endswith("吸热") else "吸热"
        heat_en = "exothermic" if heat == "放热" else "endothermic"
        dist_zh = [corr_zh[:2] + "，" + heat, reverse, other]
        dist_en = [corr_en.split(",")[0] + ", " + heat_en, reverse_en, other_en]
        solution_zh = f"{why}，属于{corr_zh}。"
        return kc_spec(
            stem_zh=f"生活现象「{case[0]}」所发生的物态变化及吸放热分别是：",
            stem_en=f"Which phase change and heat flow explain this observation? {case[2]}.",
            correct_zh=corr_zh,
            correct_en=corr_en,
            distractors_zh=dist_zh,
            distractors_en=dist_en,
            explanation_zh=solution_zh,
            explanation_en=f"{why_en}. This is {corr_en}.",
            misc_codes=(
                "jp_phase_change_heat_dir",
                "converse_confusion",
                "domain_boundary_omitted",
            ),
            steps_zh=(
                "第1步，从观察到的现象追溯物质的来源。",
                "第2步，按时间顺序列出开始和结束时的物态。",
                "第3步，设想把过程倒过来，检验吸放热方向。" + solution_zh,
            ),
        )
    case = rng.choice(
        [
            (
                "霜的形成（水蒸气直接变冰晶）",
                "凝华，放热",
                "Frost forming directly from vapor",
                "Deposition, exothermic",
            ),
            (
                "冰块在室温下化为水",
                "熔化，吸热",
                "Ice turning into liquid water",
                "Melting, endothermic",
            ),
            (
                "干冰在常温下直接变为二氧化碳气体",
                "升华，吸热",
                "Dry ice turning directly into gas",
                "Sublimation, endothermic",
            ),
        ]
    )
    corr_zh, corr_en = case[1], case[3]
    changes = {
        "凝华，放热": (
            "气态的水直接变成固态的冰晶",
            "Water vapor turns directly into solid ice",
            "升华，吸热",
            "Sublimation, endothermic",
            "液化，放热",
            "Condensation, exothermic",
        ),
        "熔化，吸热": (
            "固态的冰变成液态的水",
            "Solid ice becomes liquid water",
            "凝固，放热",
            "Freezing, exothermic",
            "升华，吸热",
            "Sublimation, endothermic",
        ),
        "升华，吸热": (
            "固体没有先变成液体就直接变成气体",
            "The solid turns directly into gas",
            "凝华，放热",
            "Deposition, exothermic",
            "汽化，吸热",
            "Vaporization, endothermic",
        ),
    }
    why, why_en, reverse, reverse_en, other, other_en = changes[corr_zh]
    heat = "放热" if corr_zh.endswith("吸热") else "吸热"
    heat_en = "exothermic" if heat == "放热" else "endothermic"
    dist_zh = [corr_zh[:2] + "，" + heat, reverse, other]
    dist_en = [corr_en.split(",")[0] + ", " + heat_en, reverse_en, other_en]
    solution_zh = f"{why}，属于{corr_zh}。"
    return kc_spec(
        stem_zh=f"自然现象「{case[0]}」所属的物态变化名称及吸放热情况是：",
        stem_en=f"Which phase change and heat flow explain this observation? {case[2]}.",
        correct_zh=corr_zh,
        correct_en=corr_en,
        distractors_zh=dist_zh,
        distractors_en=dist_en,
        explanation_zh=solution_zh,
        explanation_en=f"{why_en}. This is {corr_en}.",
        misc_codes=("jp_phase_change_heat_dir", "converse_confusion", "domain_boundary_omitted"),
        steps_zh=(
            "第1步，找出发生变化的物质。",
            "第2步，写出变化前后的物态，留心有无中间液态。",
            "第3步，给这一过程命名，再判断与环境交换能量的方向。" + solution_zh,
        ),
    )


def _jp_m2_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        solution_zh = "向外拉活塞使密闭针筒内气体体积变大、气压减小，当水的沸点降至当时水温（约 $95^\\circ\\text{C}$ ）时，水就能开始沸腾。"
        return kc_spec(
            stem_zh="在仿真实验中，密闭针筒里装有 $95^\\circ\\text{C}$ 的水。向外移动活塞，水面上方的气体膨胀，水开始沸腾。怎样解释？",
            stem_en="In a simulation, pulling the plunger of a sealed syringe containing 95°C water makes it start to boil because:",
            correct_zh="针筒内液面上方气压减小，水的沸点随气压降低而降低",
            correct_en="Lower pressure above the water lowers its boiling point",
            distractors_zh=[
                "拉活塞增加了水的内能使其温度升到 $100^\\circ\\text{C}$",
                "拉活塞使水面气压增大，沸点升高",
                "水蒸气凝华放热导致水继续升温沸腾",
            ],
            distractors_en=[
                "Pulling plunger heats water to 100°C",
                "Pulling out raises the pressure and the boiling point",
                "Deposition heats the water",
            ],
            explanation_zh=solution_zh,
            explanation_en="The pressure falls as the gas expands. Boiling can start when the boiling point falls to the water temperature, about 95°C.",
            misc_codes=(
                "domain_boundary_omitted",
                "jp_boil_pressure_temp_mix",
                "jp_phase_change_heat_dir",
            ),
            steps_zh=(
                "第1步，比较拉动前后水面上方的气压。",
                "第2步，判断水温与新沸点的关系。",
                "第3步，检查是否需要额外加热才能达到沸腾条件。" + solution_zh,
            ),
        )
    solution_zh = "高原气压低使水的沸点低于 $100^\\circ\\text{C}$；高压锅增压后，水的沸点高于当地敞口锅中的沸点，食物在更热的水中通常更快煮熟。"
    return kc_spec(
        stem_zh="在高原地区用普通敞口锅煮水时，水不到 $100^\\circ\\text{C}$ 就沸腾了；改用高压锅则能把食物更快煮熟。其物理原理是：",
        stem_en="At high altitude water boils below $100^\\circ\\text{C}$, while a pressure cooker cooks faster because:",
        correct_zh="液体的沸点随液面上方气压的增大而升高、随气压减小而降低",
        correct_en="Boiling point rises with higher surface pressure and drops at lower pressure",
        distractors_zh=[
            "气压越高水的比热容越小，因此升温更快",
            "高原地区大气压强高于标准大气压，降低了沸点",
            "高压锅阻止了水在沸腾过程中继续吸收热量",
        ],
        distractors_en=[
            "Higher pressure speeds up heating purely by reducing the specific heat of water",
            "High altitude has higher atmospheric pressure than sea level, reducing the boiling point",
            "Pressure cookers stop heat transfer during boiling",
        ],
        explanation_zh=solution_zh,
        explanation_en="At high altitude, lower air pressure lowers the boiling point. A pressure cooker raises it relative to an open pot at the same location, so food in the hotter water usually cooks faster.",
        misc_codes=(
            "jp_formula_causal_reverse",
            "jp_boil_pressure_temp_mix",
            "jp_phase_change_heat_dir",
        ),
        steps_zh=(
            "第1步，找出两种锅内液面上方的压强差别。",
            "第2步，以当地敞口锅作比较，判断水沸腾时的温度。",
            "第3步，再说明食物在沸水中煮熟的时间为何会改变。" + solution_zh,
        ),
    )


def _jp_m2_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        solution_zh = "热传递的方向只取决于温度差（高温→低温），不取决于内能总量的大小；纯冰在标准大气压下熔化时温度不变，吸热使内能增加。做功和传热是不同的过程。"
        return kc_spec(
            stem_zh="初温不同的铜块和铝块相互接触，和外界隔热，且没有外力做功。结合这一现象和物态变化知识，以下哪项可作为一般规律？",
            stem_en="Two insulated blocks at different temperatures exchange heat with each other without work. Which general statement also holds when considering phase changes?",
            correct_zh="热量总是自发地从温度高的物体向温度低的物体传递",
            correct_en="Heat spontaneously flows from higher temperature to lower temperature",
            distractors_zh=[
                "内能大的物体一定把热量传给内能小的物体",
                "物体温度不变时，其内能也绝不可能发生改变",
                "做功和热传递改变物体内能的物理本质完全相同",
            ],
            distractors_en=[
                "Flows from higher internal energy",
                "Constant temperature means constant internal energy",
                "Work and heat transfer have identical mechanism",
            ],
            explanation_zh=solution_zh,
            explanation_en="Heat direction depends solely on temperature difference, not total internal energy. When pure ice melts at 1 atm its temperature stays constant while its internal energy rises. Work and heat are distinct ways of transferring energy.",
            misc_codes=(
                "jp_heat_transfer_energy_dir",
                "jp_crystal_melt_temp_rise",
                "jp_heat_contain_temp_mix",
            ),
            steps_zh=(
                "第1步，圈出两个物体各自的初温条件。",
                "第2步，想象把热的小铜块与较冷的大铝块放在一起。",
                "第3步，检验是否能只从内能总量判断自发传热方向。" + solution_zh,
            ),
        )
    solution_zh = (
        "热量是过程量不能说“含有”；例如纯冰在恒定的标准大气压下熔化时吸热，内能增加，温度不变。"
    )
    return kc_spec(
        stem_zh="关于温度、热量与内能的关系，下列说法符合热学规律的是：",
        stem_en="Which statement correctly relates temperature, heat, and internal energy?",
        correct_zh="物体吸收热量，温度可能保持不变",
        correct_en="A body can absorb heat without changing temperature",
        distractors_zh=[
            "温度高的物体含有的热量多",
            "标准大气压下，纯冰在熔化过程中吸热，温度随之持续升高",
            "零摄氏度冰块的内能为零",
        ],
        distractors_en=[
            "Hotter objects contain more heat",
            "Pure ice at its melting point warms steadily as it melts at standard atmospheric pressure",
            "Ice at 0°C has zero internal energy",
        ],
        explanation_zh=solution_zh,
        explanation_en="Heat is energy transferred because of a temperature difference. While pure ice melts at standard atmospheric pressure, its internal energy rises at constant temperature.",
        misc_codes=(
            "jp_heat_contain_temp_mix",
            "jp_crystal_melt_temp_rise",
            "domain_boundary_omitted",
        ),
        steps_zh=(
            "第1步，区分描述物体状态的量与描述传热过程的量。",
            "第2步，回想纯冰在熔化过程中温度计的示数。",
            "第3步，检查零摄氏度是否表示分子停止热运动。" + solution_zh,
        ),
    )


def _jp_m2_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    m = rng.choice([2, 3, 5])
    dt = rng.choice([10, 20, 25])
    q_kj = int(round(4.2 * m * dt))
    if unseen:
        # Inverse solve: given Q and m, find temperature drop dt!
        solution_zh = f"由 $Q = cm\\Delta t$ 反解得 $\\Delta t = \\frac{{Q}}{{cm}} = \\frac{{{q_kj}\\times 10^3}}{{4.2\\times 10^3 \\times {m}}} = {dt}^\\circ\\text{{C}}$。"
        return kc_spec(
            stem_zh=f"已知水的比热容 $c = 4.2\\times 10^3\\text{{ J/(kg}}\\cdot^\\circ\\text{{C)}}$，${m}\\text{{ kg}}$ 热水放出 ${q_kj}\\text{{ kJ}}$ 热量后（未结冰），水温降低了多少 $^\\circ\\text{{C}}$？",
            stem_en=f"Water ($c=4.2\\times 10^3\\text{{ J/(kg}}\\cdot^\\circ\\text{{C)}}$, mass ${m}\\text{{ kg}}$) releases ${q_kj}\\text{{ kJ}}$ without a phase change. Temperature drop:",
            correct_zh=f"${dt}^\\circ\\text{{C}}$",
            correct_en=f"${dt}^\\circ\\text{{C}}$",
            distractors_zh=[
                f"${dt * m}^\\circ\\text{{C}}$",
                f"${dt / 1000:g}^\\circ\\text{{C}}$",
                f"${dt / 2:g}^\\circ\\text{{C}}$",
            ],
            distractors_en=[
                f"${dt * m}^\\circ\\text{{C}}$",
                f"${dt / 1000:g}^\\circ\\text{{C}}$",
                f"${dt / 2:g}^\\circ\\text{{C}}$",
            ],
            explanation_zh=solution_zh,
            explanation_en=f"$\\Delta t = Q/(cm) = {q_kj}/(4.2\\times {m}) = {dt}^\\circ\\text{{C}}$.",
            misc_codes=("formula_misapplied", "jp_si_area_vol_unit_err", "jp_specific_heat_dt_err"),
            steps_zh=(
                "第1步，把放出的热量与比热容换到相容的单位。",
                "第2步，求这些热水整体降低一摄氏度所放的热量。",
                "第3步，用放热总量与每度放热量的比值检查温降。" + solution_zh,
            ),
        )
    solution_zh = f"由 $Q = cm\\Delta t = 4.2\\times 10^3 \\times {m} \\times {dt} = {q_kj}\\times 10^3\\text{{ J}} = {q_kj}\\text{{ kJ}}$。"
    return kc_spec(
        stem_zh=f"已知水的比热容 $c = 4.2\\times 10^3\\text{{ J/(kg}}\\cdot^\\circ\\text{{C)}}$，让 ${m}\\text{{ kg}}$ 的水升温 ${dt}^\\circ\\text{{C}}$，若水始终为液态，需要吸收的热量为：",
        stem_en=f"Water has $c = 4.2\\times 10^3\\text{{ J/(kg}}\\cdot^\\circ\\text{{C)}}$. With no phase change, find the heat needed to warm ${m}\\text{{ kg}}$ by ${dt}^\\circ\\text{{C}}$:",
        correct_zh=f"${q_kj}\\text{{ kJ}}$",
        correct_en=f"${q_kj}\\text{{ kJ}}$",
        distractors_zh=[
            f"${int(round(4.2 * dt))}\\text{{ kJ}}$",
            f"${4.2 * m:g}\\text{{ kJ}}$",
            f"${q_kj * 1000}\\text{{ kJ}}$",
        ],
        distractors_en=[
            f"${int(round(4.2 * dt))}\\text{{ kJ}}$",
            f"${4.2 * m:g}\\text{{ kJ}}$",
            f"${q_kj * 1000}\\text{{ kJ}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"$Q = cm\\Delta t = 4.2\\times {m}\\times {dt}\\text{{ kJ}} = {q_kj}\\text{{ kJ}}$.",
        misc_codes=("formula_misapplied", "jp_specific_heat_dt_err", "jp_si_area_vol_unit_err"),
        steps_zh=(
            "第1步，分清升高了多少度和升高到多少度。",
            "第2步，根据比热容先求这些水升高一摄氏度所需的热量。",
            "第3步，按实际温升计算总热量，再检查焦与千焦的换算。" + solution_zh,
        ),
    )


def _jp_m2_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    q_in = rng.choice([200, 300, 400])
    w_out = rng.choice([60, 90, 120])
    eff = Fraction(w_out * 100, q_in)
    if unseen:
        # Inverse solve: given efficiency and useful work, find fuel heat released Q_in!
        eff_pct = int(eff) if eff.denominator == 1 else round(float(eff), 1)
        q_waste = q_in - w_out
        solution_zh = f"由 $Q_\\text{{放}} = W_\\text{{有}} / \\eta = {w_out} / {eff_pct:g}\\% = {q_in}\\text{{ kJ}}$，损失热量 $Q_\\text{{损}} = Q_\\text{{放}} - W_\\text{{有}} = {q_waste}\\text{{ kJ}}$。"
        return kc_spec(
            stem_zh=f"已知某柴油机效率为 $\\eta = {eff_pct:g}\\%$，若对外输出有用功 $W_\\text{{有}} = {w_out}\\text{{ kJ}}$，则燃料完全燃烧放出的总热量及未转化为有用功的总能量（最终以热量散出）分别是：",
            stem_en=f"A diesel engine with $\\eta={eff_pct:g}\\%$ delivers ${w_out}\\text{{ kJ}}$ useful work. Find total fuel heat released and all losses, ultimately dissipated as heat:",
            correct_zh=f"总放热 ${q_in}\\text{{ kJ}}$，损失热量 ${q_waste}\\text{{ kJ}}$",
            correct_en=f"Total heat ${q_in}\\text{{ kJ}}$, waste ${q_waste}\\text{{ kJ}}$",
            distractors_zh=[
                f"总放热 ${w_out}\\text{{ kJ}}$，损失热量 ${q_waste}\\text{{ kJ}}$",
                f"总放热 ${q_waste}\\text{{ kJ}}$，损失热量 ${q_in}\\text{{ kJ}}$",
                f"总放热 ${q_in * 2}\\text{{ kJ}}$，损失热量 ${w_out}\\text{{ kJ}}$",
            ],
            distractors_en=[
                f"Total heat ${w_out}\\text{{ kJ}}$, waste ${q_waste}\\text{{ kJ}}$",
                f"Total heat ${q_waste}\\text{{ kJ}}$, waste ${q_in}\\text{{ kJ}}$",
                f"Total heat ${q_in * 2}\\text{{ kJ}}$, waste ${w_out}\\text{{ kJ}}$",
            ],
            explanation_zh=solution_zh,
            explanation_en=f"$Q_\\text{{in}} = W/\\eta = {q_in}$ kJ; waste heat $= {q_in} - {w_out} = {q_waste}$ kJ.",
            misc_codes=("domain_boundary_omitted", "jp_heat_engine_eff_err", "formula_misapplied"),
            steps_zh=(
                "第1步，将效率百分数写成小数。",
                "第2步，从有用功反求燃料完全燃烧释放的能量。",
                "第3步，检验有用功与其余能量相加能否回到总数。" + solution_zh,
            ),
        )
    solution_zh = f"热机效率 $\\eta = \\frac{{W_{{\\text{{有}}}}}}{{Q_{{\\text{{放}}}}}} \\times 100\\% = \\frac{{{w_out}}}{{{q_in}}}\\times 100\\% = {float(eff):g}\\%$。"
    return kc_spec(
        stem_zh=f"某热机工作时燃料完全燃烧释放热量 ${q_in}\\text{{ J}}$，对外做有用功 ${w_out}\\text{{ J}}$，则该热机的效率为：",
        stem_en=f"A heat engine burns fuel releasing ${q_in}\\text{{ J}}$ and produces ${w_out}\\text{{ J}}$ of useful work. Efficiency:",
        correct_zh=f"${float(eff):g}\\%$",
        correct_en=f"${float(eff):g}\\%$",
        distractors_zh=[
            f"${100 - float(eff):g}\\%$",
            f"${100 * q_in / w_out:g}\\%$",
            f"${100 * w_out / (q_in - w_out):g}\\%$",
        ],
        distractors_en=[
            f"${100 - float(eff):g}\\%$",
            f"${100 * q_in / w_out:g}\\%$",
            f"${100 * w_out / (q_in - w_out):g}\\%$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"Efficiency $\\eta = W/Q = {w_out}/{q_in} = {float(eff):g}\\%$.",
        misc_codes=("jp_heat_engine_eff_err", "formula_misapplied", "domain_boundary_omitted"),
        steps_zh=(
            "第1步，找出热机一次工作中获得的总能量。",
            "第2步，分清有用功与损耗分别占总能量的哪一部分。",
            "第3步，算出有用部分所占比例，用百分数表示。" + solution_zh,
        ),
    )


def _jp_m3_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    rho_gcm3 = rng.choice([0.8, 1.2, 2.7, 7.9])
    rho_kgm3 = int(round(rho_gcm3 * 1000))
    if unseen:
        solution_zh = f"因为 $1\\text{{ g/cm}}^3 = 10^3\\text{{ kg/m}}^3$，所以 ${rho_kgm3} \\div 1000 = {rho_gcm3}\\text{{ g/cm}}^3$。"
        return kc_spec(
            stem_zh=f"已知某种液体或金属的密度为 ${rho_kgm3}\\text{{ kg/m}}^3$，若将其换算成实验室常用的 $\\text{{g/cm}}^3$，结果为：",
            stem_en=f"Convert density ${rho_kgm3}\\text{{ kg/m}}^3$ to $\\text{{g/cm}}^3$:",
            correct_zh=f"${rho_gcm3}\\text{{ g/cm}}^3$",
            correct_en=f"${rho_gcm3}\\text{{ g/cm}}^3$",
            distractors_zh=[
                f"${rho_gcm3 * 10:g}\\text{{ g/cm}}^3$",
                f"${rho_gcm3 / 10:g}\\text{{ g/cm}}^3$",
                f"${rho_kgm3}\\text{{ g/cm}}^3$",
            ],
            distractors_en=[
                f"${rho_gcm3 * 10:g}\\text{{ g/cm}}^3$",
                f"${rho_gcm3 / 10:g}\\text{{ g/cm}}^3$",
                f"${rho_kgm3}\\text{{ g/cm}}^3$",
            ],
            explanation_zh=solution_zh,
            explanation_en=f"Divide $\\text{{kg/m}}^3$ by $1000$ to obtain ${rho_gcm3}\\text{{ g/cm}}^3$.",
            misc_codes=(
                "jp_si_area_vol_unit_err",
                "formula_misapplied",
                "jp_density_mass_unit_mix",
            ),
            steps_zh=(
                "第1步，考虑一立方米样品有多少克。",
                "第2步，再求一立方米包含多少立方厘米。",
                "第3步，取其中一立方厘米，计算它的质量并写出密度。" + solution_zh,
            ),
        )
    solution_zh = f"因为 $1\\text{{ g/cm}}^3 = 10^3\\text{{ kg/m}}^3$，故 ${rho_gcm3}\\text{{ g/cm}}^3 = {rho_kgm3}\\text{{ kg/m}}^3$。"
    return kc_spec(
        stem_zh=f"一种均匀材料的密度为 ${rho_gcm3}\\text{{ g/cm}}^3$，换算成国际单位 $\\text{{kg/m}}^3$ 等于：",
        stem_en=f"A uniform material has density ${rho_gcm3}\\text{{ g/cm}}^3$. Convert to $\\text{{kg/m}}^3$:",
        correct_zh=f"${rho_kgm3}\\text{{ kg/m}}^3$",
        correct_en=f"${rho_kgm3}\\text{{ kg/m}}^3$",
        distractors_zh=[
            f"${int(round(rho_gcm3 * 100))}\\text{{ kg/m}}^3$",
            f"${rho_gcm3}\\text{{ kg/m}}^3$",
            f"${rho_kgm3 * 10}\\text{{ kg/m}}^3$",
        ],
        distractors_en=[
            f"${int(round(rho_gcm3 * 100))}\\text{{ kg/m}}^3$",
            f"${rho_gcm3}\\text{{ kg/m}}^3$",
            f"${rho_kgm3 * 10}\\text{{ kg/m}}^3$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"Since $1\\text{{ g/cm}}^3 = 1000\\text{{ kg/m}}^3$, the density is ${rho_kgm3}\\text{{ kg/m}}^3$.",
        misc_codes=("jp_si_area_vol_unit_err", "jp_density_mass_unit_mix", "formula_misapplied"),
        steps_zh=(
            "第1步，把一克换算为千克。",
            "第2步，在长度单位换算后求一立方厘米合多少立方米。",
            "第3步，用相同质量除以相同体积，检查单位倍率。" + solution_zh,
        ),
    )


def _jp_m3_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    m = rng.choice([4, 6, 8, 12])
    g_val = 10
    if unseen:
        G_n = m * g_val
        solution_zh = f"质量是物体所含物质的多少，不随地理位置改变，由 $m = G/g = {m}\\text{{ kg}}$ 在月球仍不变；重力方向指向当地竖直向下（球心）。"
        return kc_spec(
            stem_zh=f"某货物在地球表面测得重力为 ${G_n}\\text{{ N}}$（取 $g = 10\\text{{ N/kg}}$），若将其运送到月球表面（将月球视为均匀球体，月球表面 $g_\\text{{月}} \\approx \\frac{{1}}{{6}} g$），则该货物在月球上的质量与重力方向分别是：",
            stem_en=f"An object weighs ${G_n}\\text{{ N}}$ on Earth ($g=10\\text{{ N/kg}}$). Brought to the Moon, modeled as a uniform sphere ($g_\\text{{moon}} \\approx g/6$), find its mass and weight direction:",
            correct_zh=f"质量仍为 ${m}\\text{{ kg}}$，重力方向指向月球球心",
            correct_en=f"Mass stays ${m}\\text{{ kg}}$; weight points toward the center of the Moon",
            distractors_zh=[
                f"质量变为 ${fmt_frac(Fraction(m, 6))}\\text{{ kg}}$，重力方向竖直向下",
                f"质量仍为 ${m}\\text{{ kg}}$，在月球上没有重力",
                f"质量变为 ${G_n}\\text{{ kg}}$，重力方向背离月球球心",
            ],
            distractors_en=[
                f"Mass becomes ${fmt_frac(Fraction(m, 6))}$ kg, locally downward",
                f"Mass remains ${m}$ kg, no gravity on the Moon",
                f"Mass becomes ${G_n}$ kg, radially outward",
            ],
            explanation_zh=solution_zh,
            explanation_en=f"Mass $m = G/g = {m}$ kg is invariant across locations; weight points locally downward.",
            misc_codes=(
                "jp_balance_scale_mass_err",
                "domain_boundary_omitted",
                "jp_gravity_dir_mass_mix",
            ),
            steps_zh=(
                "第1步，先根据地球上的重力求质量。",
                "第2步，思考位置改变是否改变所含物质的多少。",
                "第3步，把月球看作均匀球体，画出引力的方向。" + solution_zh,
            ),
        )
    solution_zh = f"重力大小 $G = mg = {m}\\times 10 = {m * g_val}\\text{{ N}}$，方向竖直向下（与斜面倾角无关）。"
    return kc_spec(
        stem_zh=f"质量为 ${m}\\text{{ kg}}$ 的物体静止在倾角 $30^\\circ$ 的粗糙斜面上（取 $g = 10\\text{{ N/kg}}$），该物体所受重力的大小和方向分别是：",
        stem_en=f"A ${m}\\text{{ kg}}$ block rests on a $30^\\circ$ rough incline ($g = 10\\text{{ N/kg}}$). Find magnitude and direction of its weight:",
        correct_zh=f"${m * g_val}\\text{{ N}}$，竖直向下",
        correct_en=f"${m * g_val}\\text{{ N}}$, vertically downward",
        distractors_zh=[
            f"${m * g_val}\\text{{ N}}$，垂直斜面向下",
            f"${m * g_val // 2}\\text{{ N}}$，竖直向下",
            f"${m}\\text{{ N}}$，垂直斜面向下",
        ],
        distractors_en=[
            f"${m * g_val}\\text{{ N}}$, perpendicular into the incline",
            f"${m * g_val // 2}\\text{{ N}}$, vertically downward",
            f"${m}\\text{{ N}}$, perpendicular into the incline",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"Weight $G = mg = {m * g_val}\\text{{ N}}$ and points vertically downward regardless of rough incline angle.",
        misc_codes=("domain_boundary_omitted", "formula_misapplied", "jp_gravity_dir_mass_mix"),
        steps_zh=(
            "第1步，区分质量和重力所用的单位。",
            "第2步，利用每千克物体受到的重力求总重力。",
            "第3步，画一条铅垂线，检查斜面倾角会不会改变重力方向。" + solution_zh,
        ),
    )


def _jp_m3_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    l0 = rng.choice([10, 12])
    f1 = rng.choice([2, 3])
    dl1 = rng.choice([2, 4])
    f2 = f1 * 3
    l2 = l0 + dl1 * 3
    if unseen:
        # Inverse solve: given total lengths at f1 and f2, find natural length l0 or unknown force!
        f3 = f1 * 2
        l3 = l0 + dl1 * 2
        solution_zh = f"拉力增大 ${f2 - f1}\\text{{ N}}$ 对应伸长 ${l2} - {l0 + dl1} = {2 * dl1}\\text{{ cm}}$，故每 ${f1}\\text{{ N}}$ 伸长 ${dl1}\\text{{ cm}}$，原长 $L_0 = {l0 + dl1} - {dl1} = {l0}\\text{{ cm}}$。"
        return kc_spec(
            stem_zh=f"某弹簧在测量范围内伸长量与拉力成正比。受 ${f1}\\text{{ N}}$ 拉力时总长为 ${l0 + dl1}\\text{{ cm}}$，受 ${f2}\\text{{ N}}$ 拉力时总长为 ${l2}\\text{{ cm}}$。由此反推该弹簧的原长 $L_0$ 为：",
            stem_en=f"A linear spring measures ${l0 + dl1}\\text{{ cm}}$ under ${f1}\\text{{ N}}$ and ${l2}\\text{{ cm}}$ under ${f2}\\text{{ N}}$. Find its natural length $L_0$:",
            correct_zh=f"${l0}\\text{{ cm}}$",
            correct_en=f"${l0}\\text{{ cm}}$",
            distractors_zh=[
                f"${l0 + dl1}\\text{{ cm}}$",
                f"${l0 - dl1}\\text{{ cm}}$",
                f"${l3}\\text{{ cm}}$",
            ],
            distractors_en=[
                f"${l0 + dl1}\\text{{ cm}}$",
                f"${l0 - dl1}\\text{{ cm}}$",
                f"${l3}\\text{{ cm}}$",
            ],
            explanation_zh=solution_zh,
            explanation_en=f"An increase in length of ${2 * dl1}$ cm per ${f2 - f1}$ N means ${dl1}$ cm per ${f1}$ N, so $L_0 = {l0}$ cm.",
            misc_codes=("jp_spring_scale_two_ends", "formula_misapplied", "sign_inversion"),
            steps_zh=(
                "第1步，分别求两次测量的拉力差和长度差。",
                "第2步，求每增加一牛拉力增长的长度。",
                "第3步，从第一次的总长反推拉力为零时的长度。" + solution_zh,
            ),
        )
    solution_zh = f"伸长量与拉力成正比：${f1}\\text{{ N}}$ 伸长 ${dl1}\\text{{ cm}}$，则 ${f2}\\text{{ N}}$ 伸长 ${3 * dl1}\\text{{ cm}}$，总长 ${l0}+{3 * dl1}={l2}\\text{{ cm}}$。"
    return kc_spec(
        stem_zh=f"某轻弹簧在以下载荷范围内伸长量与拉力成正比。它的原长为 ${l0}\\text{{ cm}}$，在弹性限度内挂 ${f1}\\text{{ N}}$ 重物，静止时总长为 ${l0 + dl1}\\text{{ cm}}$；若改挂 ${f2}\\text{{ N}}$ 重物，静止后弹簧总长为：",
        stem_en=f"A light linear spring of natural length ${l0}\\text{{ cm}}$ stretches to ${l0 + dl1}\\text{{ cm}}$ under ${f1}\\text{{ N}}$. Total length under ${f2}\\text{{ N}}$:",
        correct_zh=f"${l2}\\text{{ cm}}$",
        correct_en=f"${l2}\\text{{ cm}}$",
        distractors_zh=[
            f"${(l0 + dl1) * 3}\\text{{ cm}}$",
            f"${dl1 * 3}\\text{{ cm}}$",
            f"${l0 + dl1 * 2}\\text{{ cm}}$",
        ],
        distractors_en=[
            f"${(l0 + dl1) * 3}\\text{{ cm}}$",
            f"${dl1 * 3}\\text{{ cm}}$",
            f"${l0 + dl1 * 2}\\text{{ cm}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"Extension is proportional to force: ${dl1}\\text{{ cm}}\\times 3 = {3 * dl1}\\text{{ cm}}$, so total length is ${l2}\\text{{ cm}}$.",
        misc_codes=("jp_spring_scale_two_ends", "domain_boundary_omitted", "formula_misapplied"),
        steps_zh=(
            "第1步，比较受拉前后的总长度，求第一次的伸长量。",
            "第2步，用两次拉力的比值求第二次的伸长量。",
            "第3步，检查所求的是总长还是伸长量。" + solution_zh,
        ),
    )


def _jp_m3_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    f_pull = rng.choice([8, 10, 12])
    if unseen:
        solution_zh = f"滑动摩擦力方向与相对运动方向相反（水平向左），接触面粗糙程度不变而压力加倍时，滑动摩擦力加倍为 ${2 * f_pull}\\text{{ N}}$。"
        return kc_spec(
            stem_zh=f"忽略空气阻力。用 ${f_pull}\\text{{ N}}$ 水平拉力拉着木箱在水平水泥地上向右做匀速直线运动；若在木箱上再叠放一个相同木箱（压力增大一倍、接触面粗糙程度不变），设滑动摩擦力与压力成正比，继续向右滑行时下层箱子受到地面的滑动摩擦力方向和大小变化是：",
            stem_en=f"Neglect air resistance. A crate moves right at constant speed on level ground under a horizontal pull of ${f_pull}\\text{{ N}}$. Assume kinetic friction proportional to normal force. Stacking an identical crate on top without changing the surfaces while sliding right changes the friction from the ground on the lower crate to:",
            correct_zh=f"水平向左，大小变为 ${2 * f_pull}\\text{{ N}}$",
            correct_en=f"Leftward, ${2 * f_pull}\\text{{ N}}$",
            distractors_zh=[
                f"水平向左，大小仍为 ${f_pull}\\text{{ N}}$",
                f"水平向右，大小变为 ${2 * f_pull}\\text{{ N}}$",
                f"水平向左，大小变为 ${f_pull // 2}\\text{{ N}}$",
            ],
            distractors_en=[
                f"Leftward, ${f_pull}$ N",
                f"Rightward, ${2 * f_pull}$ N",
                f"Leftward, ${f_pull // 2}$ N",
            ],
            explanation_zh=solution_zh,
            explanation_en=f"Kinetic friction opposes sliding relative to the ground (leftward here) and doubles with normal force to ${2 * f_pull}$ N.",
            misc_codes=(
                "jp_kinetic_fric_speed_area",
                "jp_friction_dir_motion",
                "formula_misapplied",
            ),
            steps_zh=(
                "第1步，先求单箱匀速运动时的摩擦力。",
                "第2步，只研究下层箱子与地面的接触处，比较前后压力。",
                "第3步，根据下层箱子相对地面的运动方向确定摩擦力方向。" + solution_zh,
            ),
        )
    solution_zh = f"匀速时 $f = {f_pull}\\text{{ N}}$；在本题模型中，水平拉力增大并未改变压力和接触面，滑动摩擦力仍为 ${f_pull}\\text{{ N}}$。"
    return kc_spec(
        stem_zh=f"用 ${f_pull}\\text{{ N}}$ 水平拉力拉水平桌面上木块做匀速直线运动；忽略空气阻力，接触面情况不变，取滑动摩擦力不随速度变化，若水平拉力增大到 ${f_pull + 5}\\text{{ N}}$，木块所受滑动摩擦力大小为：",
        stem_en=f"A ${f_pull}\\text{{ N}}$ horizontal force pulls a block at constant velocity on a level table. Neglect air drag and keep the surfaces unchanged. Assume speed-independent kinetic friction. If increased to ${f_pull + 5}\\text{{ N}}$, kinetic friction is:",
        correct_zh=f"${f_pull}\\text{{ N}}$",
        correct_en=f"${f_pull}\\text{{ N}}$",
        distractors_zh=[
            f"${f_pull + 5}\\text{{ N}}$",
            f"${5}\\text{{ N}}$",
            f"${f_pull * 2}\\text{{ N}}$",
        ],
        distractors_en=[
            f"${f_pull + 5}\\text{{ N}}$",
            f"${5}\\text{{ N}}$",
            f"${f_pull * 2}\\text{{ N}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"Here the normal force and surfaces are unchanged, so it stays ${f_pull}\\text{{ N}}$.",
        misc_codes=("domain_boundary_omitted", "formula_misapplied", "jp_kinetic_fric_speed_area"),
        steps_zh=(
            "第1步，画出原来匀速运动时的水平受力图。",
            "第2步，比较改变拉力前后压力和接触面是否改变。",
            "第3步，再判断加速时是否还可以直接用新拉力表示摩擦力。" + solution_zh,
        ),
    )


def _jp_m3_k7(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    g_val = rng.choice([20, 30, 50])
    if unseen:
        solution_zh = "压力作用在桌面上，支持力作用在木块上，木块和桌面互为施力物体与受力物体，是一对相互作用力而非平衡力。"
        return kc_spec(
            stem_zh=f"重为 ${g_val}\\text{{ N}}$ 的木块静止在水平桌面上，木块对桌面的压力和桌面对木块的支持力是什么关系？",
            stem_en=f"A ${g_val}\\text{{ N}}$ block rests on a table. The block pushing the table and the table supporting the block are:",
            correct_zh="相互作用力",
            correct_en="Action-reaction pair",
            distractors_zh=["一对平衡力", "同一施力物体发出的两个力", "大小不等的两个接触力"],
            distractors_en=[
                "Balanced force pair",
                "Forces from the same agent",
                "Unequal normal forces",
            ],
            explanation_zh=solution_zh,
            explanation_en="They act on two different bodies (table vs block), forming an action-reaction pair.",
            misc_codes=(
                "jp_action_reaction_vs_balance",
                "domain_boundary_omitted",
                "converse_confusion",
            ),
            steps_zh=(
                "第1步，把木块和桌面分别画出来。",
                "第2步，给两个力分别标出施力物体和受力物体。",
                "第3步，用是否作用在同一物体上来辨别两类力。" + solution_zh,
            ),
        )
    solution_zh = "二力平衡要求“同物、等大、反向、共线”，支持力与重力都作用在物体上。"
    return kc_spec(
        stem_zh=f"重为 ${g_val}\\text{{ N}}$ 的物体静止放在水平地面上，对物体的支持力与下列哪一个力构成一对平衡力？",
        stem_en=f"A ${g_val}\\text{{ N}}$ block rests on level ground. Which force balances the normal force on the block?",
        correct_zh="地球对物体的重力",
        correct_en="Gravity exerted by Earth on the block",
        distractors_zh=["物体对地面的压力", "物体对地球的吸引力", "使物体保持静止的惯性力"],
        distractors_en=[
            "Normal force of block on ground",
            "Gravitational pull of block on Earth",
            "An inertial force keeping the block at rest",
        ],
        explanation_zh=solution_zh,
        explanation_en="Balanced forces act on the same object with equal magnitude and opposite direction: weight balances normal force.",
        misc_codes=(
            "jp_action_reaction_vs_balance",
            "domain_boundary_omitted",
            "jp_inertia_force_miscon",
        ),
        steps_zh=(
            "第1步，只研究静止在地面上的物体。",
            "第2步，分别标出支持力与各备选力的受力物体。",
            "第3步，检验这两个力能否同时作用于它并使其保持平衡。" + solution_zh,
        ),
    )


def _jp_m4_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    f = rng.choice([600, 800, 1200])
    s_cm2 = rng.choice([200, 400])
    p_pa = int(round(f / (s_cm2 * 0.0001)))
    if unseen:
        # Inverse solve: given pressure and force, find contact area in cm^2!
        solution_zh = f"由 $S = F/p = {f}/{p_pa} = {s_cm2 * 0.0001:g}\\text{{ m}}^2$，乘以 $10^4$ 换算为 ${s_cm2}\\text{{ cm}}^2$。"
        return kc_spec(
            stem_zh=f"一重为 ${f}\\text{{ N}}$ 的机器底座静置在水平水泥地上，仅受重力和支持力，对地面产生的平均压强为 ${p_pa}\\text{{ Pa}}$，则底座与地面的接触面积是：",
            stem_en=f"A ${f}\\text{{ N}}$ machine base at rest under its own weight exerts an average pressure of ${p_pa}\\text{{ Pa}}$ on the level floor. Find its contact area in $\\text{{cm}}^2$:",
            correct_zh=f"${s_cm2}\\text{{ cm}}^2$",
            correct_en=f"${s_cm2}\\text{{ cm}}^2$",
            distractors_zh=[
                f"${s_cm2 // 10}\\text{{ cm}}^2$",
                f"${s_cm2 * 10}\\text{{ cm}}^2$",
                f"${s_cm2 * 100}\\text{{ cm}}^2$",
            ],
            distractors_en=[
                f"${s_cm2 // 10}\\text{{ cm}}^2$",
                f"${s_cm2 * 10}\\text{{ cm}}^2$",
                f"${s_cm2 * 100}\\text{{ cm}}^2$",
            ],
            explanation_zh=solution_zh,
            explanation_en=f"$S = F/p = {s_cm2 * 0.0001:g}\\text{{ m}}^2 = {s_cm2}\\text{{ cm}}^2$.",
            misc_codes=(
                "jp_solid_pressure_area_err",
                "jp_si_area_vol_unit_err",
                "formula_misapplied",
            ),
            steps_zh=(
                "第1步，以机器底座为研究对象，确定地面承担的压力。",
                "第2步，从压强和压力反求以平方米计的面积。",
                "第3步，根据正方形的边长换算关系核对平方厘米数。" + solution_zh,
            ),
        )
    solution_zh = f"$S = {s_cm2}\\text{{ cm}}^2 = {s_cm2 * 0.0001:g}\\text{{ m}}^2$，故 $p = \\frac{{F}}{{S}} = \\frac{{{f}}}{{{s_cm2 * 0.0001:g}}} = {p_pa}\\text{{ Pa}}$。"
    return kc_spec(
        stem_zh=f"某长方体物块重 ${f}\\text{{ N}}$，静置在水平地面，仅受重力和支持力，接触面积为 ${s_cm2}\\text{{ cm}}^2$，它对地面的平均压强为：",
        stem_en=f"A ${f}\\text{{ N}}$ block resting under its own weight contacts a level floor over ${s_cm2}\\text{{ cm}}^2$. Average pressure on the level floor:",
        correct_zh=f"${p_pa}\\text{{ Pa}}$",
        correct_en=f"${p_pa}\\text{{ Pa}}$",
        distractors_zh=[
            f"${f / s_cm2:g}\\text{{ Pa}}$",
            f"${p_pa // 100}\\text{{ Pa}}$",
            f"${p_pa * 10}\\text{{ Pa}}$",
        ],
        distractors_en=[
            f"${f / s_cm2:g}\\text{{ Pa}}$",
            f"${p_pa // 100}\\text{{ Pa}}$",
            f"${p_pa * 10}\\text{{ Pa}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"Convert $S = {s_cm2}\\text{{ cm}}^2 = {s_cm2 * 0.0001:g}\\text{{ m}}^2$; $p = F/S = {p_pa}\\text{{ Pa}}$.",
        misc_codes=("jp_solid_pressure_area_err", "jp_si_area_vol_unit_err", "formula_misapplied"),
        steps_zh=(
            "第1步，画出竖直方向的受力，判断压力大小。",
            "第2步，由平方厘米换算成平方米。",
            "第3步，把力分摊到接触面上，用单位检查结果。" + solution_zh,
        ),
    )


def _jp_m4_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    h_tot = rng.choice([50, 60, 80])
    h_bot = rng.choice([10, 15, 20])
    depth_cm = h_tot - h_bot
    p_pa = 100 * depth_cm
    if unseen:
        # Unknown liquid density from pressure and depth!
        rho_l = rng.choice([800, 1200])
        h_cm = rng.choice([25, 50])
        p_liq = rho_l * 10 * h_cm // 100
        solution_zh = f"先换算深度 $h = {h_cm / 100:g}\\text{{ m}}$，由 $\\rho = \\frac{{p}}{{gh}} = \\frac{{{p_liq}}}{{10 \\times {h_cm / 100:g}}} = {rho_l}\\text{{ kg/m}}^3$。"
        return kc_spec(
            stem_zh=f"某均匀静止液体中距自由液面竖直深度 $h = {h_cm}\\text{{ cm}}$ 处测得液体产生的压强（不含大气压）为 ${p_liq}\\text{{ Pa}}$（取 $g=10\\text{{ N/kg}}$），则该液体的密度为：",
            stem_en=f"At depth ${h_cm}\\text{{ cm}}$ below the free surface, the gauge pressure due to a uniform liquid at rest is ${p_liq}\\text{{ Pa}}$. Find the density using $g=10\\text{{ N/kg}}$:",
            correct_zh=f"${rho_l}\\text{{ kg/m}}^3$",
            correct_en=f"${rho_l}\\text{{ kg/m}}^3$",
            distractors_zh=[
                f"${rho_l // 100}\\text{{ kg/m}}^3$",
                f"${rho_l * 10}\\text{{ kg/m}}^3$",
                f"${rho_l // 2}\\text{{ kg/m}}^3$",
            ],
            distractors_en=[
                f"${rho_l // 100}\\text{{ kg/m}}^3$",
                f"${rho_l * 10}\\text{{ kg/m}}^3$",
                f"${rho_l // 2}\\text{{ kg/m}}^3$",
            ],
            explanation_zh=solution_zh,
            explanation_en=f"Convert $h = {h_cm / 100:g}$ m; $\\rho = p/(gh) = {rho_l}\\text{{ kg/m}}^3$.",
            misc_codes=("jp_si_area_vol_unit_err", "formula_misapplied", "jp_liquid_pressure_area"),
            steps_zh=(
                "第1步，确认测得的是液体自身产生的压强。",
                "第2步，把测点到自由液面的竖直距离化成米。",
                "第3步，从液柱产生的压强反求密度，再代回原式验证。" + solution_zh,
            ),
        )
    solution_zh = f"液体压强公式 $p = \\rho gh$ 中 $h$ 为到自由液面的竖直深度：$h = {h_tot}-{h_bot} = {depth_cm}\\text{{ cm}} = {depth_cm / 100:g}\\text{{ m}}$，得 $p = {p_pa}\\text{{ Pa}}$。"
    return kc_spec(
        stem_zh=f"容器内静水深 ${h_tot}\\text{{ cm}}$，水中 $A$ 点在水平底面上方 ${h_bot}\\text{{ cm}}$（$\\rho_{{\\text{{水}}}}=10^3\\text{{ kg/m}}^3, g=10\\text{{ N/kg}}$），则水在 $A$ 点产生的压强为：",
        stem_en=f"A tank holds water ${h_tot}\\text{{ cm}}$ deep. Point $A$ is ${h_bot}\\text{{ cm}}$ above the bottom. Find the gauge pressure at $A$ due to the still water only. Use $\\rho=1000\\text{{ kg/m}}^3$ and $g=10\\text{{ N/kg}}$:",
        correct_zh=f"${p_pa}\\text{{ Pa}}$",
        correct_en=f"${p_pa}\\text{{ Pa}}$",
        distractors_zh=[
            f"${100 * h_bot}\\text{{ Pa}}$",
            f"${100 * h_tot}\\text{{ Pa}}$",
            f"${p_pa * 10}\\text{{ Pa}}$",
        ],
        distractors_en=[
            f"${100 * h_bot}\\text{{ Pa}}$",
            f"${100 * h_tot}\\text{{ Pa}}$",
            f"${p_pa * 10}\\text{{ Pa}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"Depth $h$ is measured from the free surface: $h = {depth_cm}\\text{{ cm}}$, so $p = \\rho g h = {p_pa}\\text{{ Pa}}$.",
        misc_codes=(
            "jp_liquid_depth_from_bottom",
            "jp_liquid_pressure_area",
            "jp_si_area_vol_unit_err",
        ),
        steps_zh=(
            "第1步，画出容器底、测点和自由液面的位置。",
            "第2步，找出测点上方水柱的竖直高度并用米表示。",
            "第3步，用该水柱产生的压强核对量级。" + solution_zh,
        ),
    )


def _jp_m4_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    g_w = rng.choice([12, 15, 18])
    f_show = rng.choice([4, 5, 7])
    f_buoy = g_w - f_show
    if unseen:
        # Inverse solve: given F_buoy and reading in water, find weight in air!
        solution_zh = f"由三力平衡 $G = F_\\text{{示}} + F_\\text{{浮}} = {f_show} + {f_buoy} = {g_w}\\text{{ N}}$。"
        return kc_spec(
            stem_zh=f"将一金属块悬挂静止并完全浸没在水中（不接触容器，忽略空气浮力），弹簧测力计示数为 ${f_show}\\text{{ N}}$，已知它此时受到水的浮力为 ${f_buoy}\\text{{ N}}$，则该金属块在空气中的重力为：",
            stem_en=f"Neglect air buoyancy. A metal block at rest fully submerged in water without touching the container reads ${f_show}\\text{{ N}}$ on a spring scale with buoyant force ${f_buoy}\\text{{ N}}$. Find its weight in air:",
            correct_zh=f"${g_w}\\text{{ N}}$",
            correct_en=f"${g_w}\\text{{ N}}$",
            distractors_zh=[
                f"${f_show + 2 * f_buoy}\\text{{ N}}$",
                f"${f_buoy}\\text{{ N}}$",
                f"${f_show}\\text{{ N}}$",
            ],
            distractors_en=[
                f"${f_show + 2 * f_buoy}\\text{{ N}}$",
                f"${f_buoy}\\text{{ N}}$",
                f"${f_show}\\text{{ N}}$",
            ],
            explanation_zh=solution_zh,
            explanation_en=f"Equilibrium gives $G = F_\\text{{scale}} + F_b = {g_w}$ N.",
            misc_codes=(
                "formula_misapplied",
                "domain_boundary_omitted",
                "jp_buoyancy_weighing_swap",
            ),
            steps_zh=(
                "第1步，把测力计示数标在图中的拉力旁。",
                "第2步，标出浮力和重力方向。",
                "第3步，利用金属块静止的条件，从两个已知力反求重力。" + solution_zh,
            ),
        )
    solution_zh = f"由称重法测浮力：$F_{{\\text{{浮}}}} = G - F_{{\\text{{示}}}} = {g_w} - {f_show} = {f_buoy}\\text{{ N}}$。"
    return kc_spec(
        stem_zh=f"忽略空气浮力，两次均静止且不接触容器。弹簧测力计下挂一金属块在空气中示数为 ${g_w}\\text{{ N}}$，将其全部浸没在水中时示数变为 ${f_show}\\text{{ N}}$，则金属块受到的浮力为：",
        stem_en=f"Neglect air buoyancy. A freely suspended stationary metal block weighs ${g_w}\\text{{ N}}$ in air and reads ${f_show}\\text{{ N}}$ when submerged in water. Buoyant force:",
        correct_zh=f"${f_buoy}\\text{{ N}}$",
        correct_en=f"${f_buoy}\\text{{ N}}$",
        distractors_zh=[f"${f_show}\\text{{ N}}$", f"${g_w}\\text{{ N}}$", "$0\\text{ N}$"],
        distractors_en=[f"${f_show}\\text{{ N}}$", f"${g_w}\\text{{ N}}$", "$0\\text{ N}$"],
        explanation_zh=solution_zh,
        explanation_en=f"By spring-scale weighing method, $F_B = G - T = {g_w} - {f_show} = {f_buoy}\\text{{ N}}$.",
        misc_codes=(
            "jp_buoyancy_weighing_swap",
            "jp_buoyancy_sink_bottom_zero",
            "domain_boundary_omitted",
        ),
        steps_zh=(
            "第1步，区分金属块在空气中和在水中时受到的力。",
            "第2步，画出浸没后拉力、浮力与重力的方向。",
            "第3步，用平衡关系求浮力，检查两次示数之差。" + solution_zh,
        ),
    )


def _jp_m4_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    v_cm3 = rng.choice([200, 400, 500])
    f_b = Fraction(v_cm3, 100)
    if unseen:
        # Given buoyant force in alcohol (0.8 g/cm^3), find displaced volume in cm^3!
        f_alc = Fraction(8 * v_cm3, 1000)
        solution_zh = f"由 $V_\\text{{排}} = \\frac{{F_\\text{{浮}}}}{{\\rho_\\text{{液}}g}} = \\frac{{{float(f_alc):g}}}{{800\\times 10}} = {v_cm3 * 1e-6:g}\\text{{ m}}^3 = {v_cm3}\\text{{ cm}}^3$。"
        return kc_spec(
            stem_zh=f"将某实心物块浸入密度为 $0.8\\times 10^3\\text{{ kg/m}}^3$ 的酒精中，物块不接触容器，静止时测得其受到的浮力为 ${float(f_alc):g}\\text{{ N}}$（取 $g=10\\text{{ N/kg}}$），则该物块排开酒精的体积为：",
            stem_en=f"A block at rest clear of the container in alcohol ($\\rho=800\\text{{ kg/m}}^3$) experiences ${float(f_alc):g}\\text{{ N}}$ buoyant force. Use $g=10\\text{{ N/kg}}$ to find $V_\\text{{disp}}$ in $\\text{{cm}}^3$:",
            correct_zh=f"${v_cm3}\\text{{ cm}}^3$",
            correct_en=f"${v_cm3}\\text{{ cm}}^3$",
            distractors_zh=[
                f"${v_cm3 * 10}\\text{{ cm}}^3$",
                f"${v_cm3 // 2}\\text{{ cm}}^3$",
                f"${int(round(float(f_alc) * 100))}\\text{{ cm}}^3$",
            ],
            distractors_en=[
                f"${v_cm3 * 10}\\text{{ cm}}^3$",
                f"${v_cm3 // 2}\\text{{ cm}}^3$",
                f"${int(round(float(f_alc) * 100))}\\text{{ cm}}^3$",
            ],
            explanation_zh=solution_zh,
            explanation_en=f"$V_\\text{{disp}} = F_b / (\\rho_\\text{{alc}} g) = {v_cm3 * 1e-6:g}\\text{{ m}}^3 = {v_cm3}\\text{{ cm}}^3$.",
            misc_codes=(
                "jp_si_area_vol_unit_err",
                "jp_buoyancy_v_disp_mix",
                "domain_boundary_omitted",
            ),
            steps_zh=(
                "第1步，找出酒精的密度及浮力。",
                "第2步，由排开的酒精所受重力求质量。",
                "第3步，用这部分酒精的质量和密度求体积，再换算单位。" + solution_zh,
            ),
        )
    solution_zh = f"全部浸没时 $V_{{\\text{{排}}}} = V_{{\\text{{物}}}} = {v_cm3}\\times 10^{{-6}}\\text{{ m}}^3$，$F_{{\\text{{浮}}}} = \\rho_{{\\text{{水}}}} g V_{{\\text{{排}}}} = {float(f_b):g}\\text{{ N}}$。"
    return kc_spec(
        stem_zh=f"体积为 ${v_cm3}\\text{{ cm}}^3$ 的实心金属块全部浸没在静水中且不接触容器（$\\rho_{{\\text{{水}}}}=1.0\\times 10^3\\text{{ kg/m}}^3,\\; g=10\\text{{ N/kg}}$），则它排开水的体积与所受浮力分别为：",
        stem_en=f"A ${v_cm3}\\text{{ cm}}^3$ solid metal block is fully submerged in still water without touching the container ($\\rho=1000\\text{{ kg/m}}^3, g=10\\text{{ N/kg}}$). Displaced volume and buoyant force:",
        correct_zh=f"${v_cm3}\\text{{ cm}}^3$，${float(f_b):g}\\text{{ N}}$",
        correct_en=f"${v_cm3}\\text{{ cm}}^3$, ${float(f_b):g}\\text{{ N}}$",
        distractors_zh=[
            f"${v_cm3}\\text{{ cm}}^3$，${float(f_b * 10):g}\\text{{ N}}$",
            f"${v_cm3 // 2}\\text{{ cm}}^3$，${float(f_b / 2):g}\\text{{ N}}$",
            f"${v_cm3}\\text{{ cm}}^3$，${float(f_b / 10):g}\\text{{ N}}$",
        ],
        distractors_en=[
            f"${v_cm3}\\text{{ cm}}^3$, ${float(f_b * 10):g}\\text{{ N}}$",
            f"${v_cm3 // 2}\\text{{ cm}}^3$, ${float(f_b / 2):g}\\text{{ N}}$",
            f"${v_cm3}\\text{{ cm}}^3$, ${float(f_b / 10):g}\\text{{ N}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"Fully submerged $V_{{\\text{{disp}}}} = {v_cm3}\\times 10^{{-6}}\\text{{ m}}^3$, so $F_B = \\rho g V = {float(f_b):g}\\text{{ N}}$.",
        misc_codes=("jp_si_area_vol_unit_err", "jp_buoyancy_v_disp_mix", "formula_misapplied"),
        steps_zh=(
            "第1步，先判断物体在液面以下的体积。",
            "第2步，换算立方厘米与立方米。",
            "第3步，由排开水的质量求其重力，再与浮力联系起来。" + solution_zh,
        ),
    )


def _jp_m4_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    g_w = rng.choice([4, 6, 8])
    if unseen:
        solution_zh = "轮船始终漂浮故 $F_\\text{浮} = G$ 保持不变；海水密度 $\\rho_\\text{液}$ 增大，由 $V_\\text{排} = F_\\text{浮}/(\\rho_\\text{液}g)$ 知排开海水体积变小。"
        return kc_spec(
            stem_zh=f"将同一艘重为 ${g_w}\\times 10^6\\text{{ N}}$ 的轮船从淡水河驶入密度更大的大海（船重不变，比较两地静止漂浮状态，忽略空气浮力和表面张力），则轮船受到的浮力与排液体积分别怎样变化？",
            stem_en=f"A ${g_w}\\times 10^6\\text{{ N}}$ ship sails from river water into denser seawater at constant weight. Compare the two floating equilibria, ignoring air buoyancy and surface tension. How do buoyant force and displaced volume ($V_\\text{{disp}}$) change?",
            correct_zh="浮力不变，浸入体积变小",
            correct_en="Buoyant force unchanged; submerged volume decreases",
            distractors_zh=[
                "浮力变大，浸入体积变小",
                "浮力变大，浸入体积不变",
                "浮力变小，浸入体积变大",
            ],
            distractors_en=[
                "Buoyant force increases, volume decreases",
                "Buoyant force increases, volume unchanged",
                "Buoyant force decreases, volume increases",
            ],
            explanation_zh=solution_zh,
            explanation_en="Floating gives $F_b = G$ (constant); larger seawater density lowers $V_\\text{disp}$.",
            misc_codes=("domain_boundary_omitted", "jp_buoyancy_v_disp_mix", "formula_misapplied"),
            steps_zh=(
                "第1步，比较两次静止漂浮时轮船所受的重力。",
                "第2步，用竖直方向的受力平衡判断浮力。",
                "第3步，再看密度变化时需要排开多少海水。" + solution_zh,
            ),
        )
    solution_zh = f"漂浮时二力平衡故 $F_{{\\text{{浮}}}} = G = {g_w}\\text{{ N}}$，再由阿基米德原理 $G_{{\\text{{排}}}} = F_{{\\text{{浮}}}} = {g_w}\\text{{ N}}$。"
    return kc_spec(
        stem_zh=f"将一重为 ${g_w}\\text{{ N}}$ 的实心木块放入足够多的清水中，静止后木块漂浮在水面上且不接触容器（忽略空气浮力和表面张力），此时木块受到的浮力与排开水的重力分别是：",
        stem_en=f"A ${g_w}\\text{{ N}}$ wooden block floats freely at rest in water. Ignore air buoyancy and surface tension. Find buoyant force and weight of displaced water:",
        correct_zh=f"${g_w}\\text{{ N}}$ 与 ${g_w}\\text{{ N}}$",
        correct_en=f"${g_w}\\text{{ N}}$ and ${g_w}\\text{{ N}}$",
        distractors_zh=[
            f"大于 ${g_w}\\text{{ N}}$ 与 ${g_w}\\text{{ N}}$",
            f"${g_w // 2}\\text{{ N}}$ 与 ${g_w}\\text{{ N}}$",
            f"${g_w}\\text{{ N}}$ 与 ${2 * g_w}\\text{{ N}}$",
        ],
        distractors_en=[
            f"Greater than ${g_w}\\text{{ N}}$ and ${g_w}\\text{{ N}}$",
            f"${g_w // 2}\\text{{ N}}$ and ${g_w}\\text{{ N}}$",
            f"${g_w}\\text{{ N}}$ and ${2 * g_w}\\text{{ N}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"Floating equilibrium gives $F_B = G = {g_w}\\text{{ N}}$, and Archimedes gives $G_{{\\text{{disp}}}} = F_B = {g_w}\\text{{ N}}$.",
        misc_codes=(
            "jp_float_sink_density_err",
            "domain_boundary_omitted",
            "jp_buoyancy_v_disp_mix",
        ),
        steps_zh=(
            "第1步，检查木块是否与容器接触。",
            "第2步，只画木块的竖直受力图，求出水对它的浮力。",
            "第3步，再换到排开的水，判断其重力与浮力的关系。" + solution_zh,
        ),
    )


def _jp_m5_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    l1 = rng.choice([20, 30])
    l2 = rng.choice([10, 15])
    f2 = rng.choice([40, 60, 80])
    f1 = fmt_frac(Fraction(f2 * l2, l1))
    if unseen:
        # Inverse solve: given F1, F2, L2, find required effort arm L1!
        solution_zh = f"由杠杆平衡 $F_1 L_1 = F_2 L_2$ 得 $L_1 = \\frac{{{f2}\\times {l2}}}{{{f1}}} = {l1}\\text{{ cm}}$。"
        return kc_spec(
            stem_zh=f"一轻质杠杆在水平位置平衡，已知阻力 $F_2 = {f2}\\text{{ N}}$、阻力臂 $L_2 = {l2}\\text{{ cm}}$，若要求只用 $F_1 = {f1}\\text{{ N}}$ 的动力就能使杠杆平衡，则动力臂 $L_1$ 应为：",
            stem_en=f"A light, balanced horizontal lever has load $F_2={f2}\\text{{ N}}$ at arm $L_2={l2}\\text{{ cm}}$. What effort arm $L_1$ allows balancing with $F_1={f1}\\text{{ N}}$?",
            correct_zh=f"${l1}\\text{{ cm}}$",
            correct_en=f"${l1}\\text{{ cm}}$",
            distractors_zh=[
                f"${l2}\\text{{ cm}}$",
                f"${l1 * 2}\\text{{ cm}}$",
                f"${fmt_frac(Fraction(l2, 2))}\\text{{ cm}}$",
            ],
            distractors_en=[
                f"${l2}\\text{{ cm}}$",
                f"${l1 * 2}\\text{{ cm}}$",
                f"${fmt_frac(Fraction(l2, 2))}\\text{{ cm}}$",
            ],
            explanation_zh=solution_zh,
            explanation_en=f"$L_1 = F_2 L_2 / F_1 = ({f2}\\times {l2})/{f1} = {l1}$ cm.",
            misc_codes=(
                "jp_lever_arm_rod_len",
                "formula_misapplied",
                "jp_lever_balance_torque_err",
            ),
            steps_zh=(
                "第1步，把两个力及各自对应的力臂分别标在图上。",
                "第2步，从两边转动效果相抵写出平衡条件。",
                "第3步，反求动力臂并检查两力之比与两力臂之比。" + solution_zh,
            ),
        )
    solution_zh = f"由杠杆平衡条件 $F_1 L_1 = F_2 L_2$，得 $F_1 = \\frac{{{f2}\\times {l2}}}{{{l1}}} = {f1}\\text{{ N}}$。"
    return kc_spec(
        stem_zh=f"水平平衡的轻质杠杆动力臂 $L_1 = {l1}\\text{{ cm}}$，阻力臂 $L_2 = {l2}\\text{{ cm}}$，阻力 $F_2 = {f2}\\text{{ N}}$，则动力 $F_1$ 为：",
        stem_en=f"A light horizontal lever balances with effort arm $L_1 = {l1}\\text{{ cm}}$, load arm $L_2 = {l2}\\text{{ cm}}$, and load $F_2 = {f2}\\text{{ N}}$. Effort $F_1$:",
        correct_zh=f"${f1}\\text{{ N}}$",
        correct_en=f"${f1}\\text{{ N}}$",
        distractors_zh=[
            f"${fmt_frac(Fraction(f2 * l1, l2))}\\text{{ N}}$",
            f"${f2}\\text{{ N}}$",
            f"${fmt_frac(Fraction(f2 * l2, 2 * l1))}\\text{{ N}}$",
        ],
        distractors_en=[
            f"${fmt_frac(Fraction(f2 * l1, l2))}\\text{{ N}}$",
            f"${f2}\\text{{ N}}$",
            f"${fmt_frac(Fraction(f2 * l2, 2 * l1))}\\text{{ N}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"From $F_1 L_1 = F_2 L_2$, $F_1 = ({f2}\\times {l2})/{l1} = {f1}\\text{{ N}}$.",
        misc_codes=("jp_lever_balance_torque_err", "jp_lever_arm_rod_len", "formula_misapplied"),
        steps_zh=(
            "第1步，找出动力和阻力各自对应的力臂。",
            "第2步，比较两个力使杠杆转动的效果。",
            "第3步，算出动力，再用省力还是费力核对。" + solution_zh,
        ),
    )


def _jp_m5_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    n = rng.choice([2, 3, 4])
    g_obj = rng.choice([120, 240, 360])
    g_pul = rng.choice([24, 36])
    f_pull = Fraction(g_obj + g_pul, n)
    if unseen:
        # Rope displacement s = n * h and movable pulley weight!
        h = rng.choice([2, 3, 4])
        s_rope = n * h
        solution_zh = f"自由端移动距离 $s = nh = {n}\\times {h} = {s_rope}\\text{{ m}}$；拉力 $F = (G_\\text{{物}} + G_\\text{{动}})/n = {fmt_frac(f_pull)}\\text{{ N}}$。"
        return kc_spec(
            stem_zh=f"用 $n = {n}$ 段竖直绳承重的滑轮组把重 ${g_obj}\\text{{ N}}$ 的货箱匀速升高 ${h}\\text{{ m}}$（动滑轮重 ${g_pul}\\text{{ N}}$，绳不可伸长，不计绳重与摩擦），则自由端绳子拉过的距离 $s$ 与拉力 $F$ 分别是：",
            stem_en=f"A frictionless system with vertical supporting strands and a massless inextensible rope ($n={n}$) lifts a load of ${g_obj}\\text{{ N}}$ by ${h}\\text{{ m}}$ at constant speed (movable pulley ${g_pul}\\text{{ N}}$). Find rope travel $s$ and pull $F$:",
            correct_zh=f"$s = {s_rope}\\text{{ m}}$，$F = {fmt_frac(f_pull)}\\text{{ N}}$",
            correct_en=f"$s={s_rope}$ m, $F={fmt_frac(f_pull)}$ N",
            distractors_zh=[
                f"$s = {h}\\text{{ m}}$，$F = {fmt_frac(f_pull)}\\text{{ N}}$",
                f"$s = {s_rope}\\text{{ m}}$，$F = {fmt_frac(Fraction(g_obj, n))}\\text{{ N}}$",
                f"$s = {s_rope + h}\\text{{ m}}$，$F = {g_obj + g_pul}\\text{{ N}}$",
            ],
            distractors_en=[
                f"$s={h}$ m, $F={fmt_frac(f_pull)}$ N",
                f"$s={s_rope}$ m, $F={fmt_frac(Fraction(g_obj, n))}$ N",
                f"$s={s_rope + h}$ m, $F={g_obj + g_pul}$ N",
            ],
            explanation_zh=solution_zh,
            explanation_en=f"$s = nh = {s_rope}$ m and $F = (G_\\text{{load}} + G_\\text{{pul}})/n = {fmt_frac(f_pull)}$ N.",
            misc_codes=("jp_pulley_rope_n_count", "domain_boundary_omitted", "formula_misapplied"),
            steps_zh=(
                "第1步，在动滑轮每上升一米时，分别检查各承重段缩短多少。",
                "第2步，由总绳长不变求自由端拉过的长度。",
                "第3步，把动滑轮和货箱一起作为研究对象，用匀速条件求拉力。" + solution_zh,
            ),
        )
    solution_zh = f"忽略绳重摩擦时 $F = \\frac{{G_{{\\text{{物}}}} + G_{{\\text{{动}}}}}}{{n}} = \\frac{{{g_obj}+{g_pul}}}{{{n}}} = {fmt_frac(f_pull)}\\text{{ N}}$。"
    return kc_spec(
        stem_zh=f"用竖直承重绳段数 $n = {n}$ 的滑轮组匀速提升重 ${g_obj}\\text{{ N}}$ 的物体，若动滑轮重 ${g_pul}\\text{{ N}}$（绳不可伸长，不计绳重与摩擦），则绳端拉力 $F$ 为：",
        stem_en=f"A pulley system with $n={n}$ vertical supporting strands lifts a ${g_obj}\\text{{ N}}$ load with a ${g_pul}\\text{{ N}}$ movable pulley at constant speed (massless inextensible rope, no friction). Rope tension $F$:",
        correct_zh=f"${fmt_frac(f_pull)}\\text{{ N}}$",
        correct_en=f"${fmt_frac(f_pull)}\\text{{ N}}$",
        distractors_zh=[
            f"${fmt_frac(Fraction(g_obj, n))}\\text{{ N}}$",
            f"${g_obj + g_pul}\\text{{ N}}$",
            f"${fmt_frac(Fraction(g_obj + g_pul, n + 1))}\\text{{ N}}$",
        ],
        distractors_en=[
            f"${fmt_frac(Fraction(g_obj, n))}\\text{{ N}}$",
            f"${g_obj + g_pul}\\text{{ N}}$",
            f"${fmt_frac(Fraction(g_obj + g_pul, n + 1))}\\text{{ N}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"$F = (G_{{\\text{{load}}}} + G_{{\\text{{pulley}}}})/n = ({g_obj}+{g_pul})/{n} = {fmt_frac(f_pull)}\\text{{ N}}$.",
        misc_codes=("domain_boundary_omitted", "formula_misapplied", "jp_pulley_rope_n_count"),
        steps_zh=(
            "第1步，将货物和随它一起运动的动滑轮看成整体。",
            "第2步，只数直接向上提这个整体的绳段。",
            "第3步，根据整体匀速运动，计算每段绳子的拉力。" + solution_zh,
        ),
    )


def _jp_m5_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    g_w = rng.choice([30, 50, 80])
    d = rng.choice([10, 15, 20])
    if unseen:
        # Soccer kick or pushing stationary wall (no force during flight OR zero displacement!)
        f_push = rng.choice([100, 150, 200])
        solution_zh = "做功两个必要因素缺一不可：作用在物体上的力、物体在力的方向上通过的距离。车未动即 $s=0$，做功为 $0\\text{ J}$。"
        return kc_spec(
            stem_zh=f"在力学模拟中，用 ${f_push}\\text{{ N}}$ 的水平推力推一辆停在车库的大货车，货车纹丝未动，持续推了 $5\\text{{ s}}$，此过程中推力对货车做的功是多少：",
            stem_en=f"In a simulation, a horizontal force pushes a rigid parked truck with ${f_push}\\text{{ N}}$ for $5\\text{{ s}}$ without moving it. Work done on the truck by the push:",
            correct_zh="$0\\text{ J}$",
            correct_en="$0\\text{ J}$",
            distractors_zh=[
                f"${f_push * 5}\\text{{ J}}$",
                f"${f_push}\\text{{ J}}$",
                f"${f_push // 5}\\text{{ J}}$",
            ],
            distractors_en=[f"${f_push * 5}$ J", f"${f_push}$ J", f"${f_push // 5}$ J"],
            explanation_zh=solution_zh,
            explanation_en="Work requires both force and displacement along the force; zero displacement means $W = 0$ J.",
            misc_codes=("formula_misapplied", "jp_work_zero_perp_miss", "jp_power_vs_work_mix"),
            steps_zh=(
                "第1步，圈出受力物体。",
                "第2步，检查题目给的是持续时间还是沿力方向移动的距离。",
                "第3步，用做功的两个必要条件判断推力对车做的功。" + solution_zh,
            ),
        )
    solution_zh = (
        "拉力方向竖直向上，水桶沿水平方向移动，在拉力方向上没有移动距离，故 $W = 0\\text{ J}$。"
    )
    return kc_spec(
        stem_zh=f"某同学用竖直向上的力提着重 ${g_w}\\text{{ N}}$ 的水桶在水平路面上保持桶高不变，匀速前进了 ${d}\\text{{ m}}$，此过程中手对水桶的拉力所做的功为：",
        stem_en=f"A student carries a ${g_w}\\text{{ N}}$ bucket horizontally at a constant speed and height for ${d}\\text{{ m}}$. Work done by the upward lifting force:",
        correct_zh="$0\\text{ J}$",
        correct_en="$0\\text{ J}$",
        distractors_zh=[
            f"${g_w * d}\\text{{ J}}$",
            f"${g_w * d // 2}\\text{{ J}}$",
            f"${g_w + d}\\text{{ J}}$",
        ],
        distractors_en=[
            f"${g_w * d}\\text{{ J}}$",
            f"${g_w * d // 2}\\text{{ J}}$",
            f"${g_w + d}\\text{{ J}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en="The upward force is perpendicular to horizontal displacement, so $W = 0\\text{ J}$.",
        misc_codes=("jp_work_zero_perp_miss", "domain_boundary_omitted", "formula_misapplied"),
        steps_zh=(
            "第1步，只研究手对桶的拉力。",
            "第2步，画出桶的移动方向和拉力方向。",
            "第3步，找出沿拉力方向移动的距离，判断做功情况。" + solution_zh,
        ),
    )


def _jp_m5_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    f = rng.choice([2000, 3000, 4000])
    v = rng.choice([15, 20, 25])
    p_kw = f * v // 1000
    if unseen:
        # Inverse solve: given constant power and speed, find tractive force!
        solution_zh = f"先换算功率 $P = {p_kw}\\text{{ kW}} = {p_kw * 1000}\\text{{ W}}$，再由 $F = P/v = {p_kw * 1000}/{v} = {f}\\text{{ N}}$（匀速时阻力等于牵引力）。"
        return kc_spec(
            stem_zh=f"一辆卡车在平直高速路上以 ${p_kw}\\text{{ kW}}$ 的恒定牵引功率、${v}\\text{{ m/s}}$ 的速度匀速行驶，牵引力沿运动方向，所受总阻力的大小为：",
            stem_en=f"A truck drives straight on a level road at constant speed ${v}\\text{{ m/s}}$ with tractive power ${p_kw}\\text{{ kW}}$. Find the total resistive force in magnitude:",
            correct_zh=f"${f}\\text{{ N}}$",
            correct_en=f"${f}\\text{{ N}}$",
            distractors_zh=[
                f"${f // 1000}\\text{{ N}}$",
                f"${p_kw * v}\\text{{ N}}$",
                f"${f * 2}\\text{{ N}}$",
            ],
            distractors_en=[
                f"${f // 1000}\\text{{ N}}$",
                f"${p_kw * v}\\text{{ N}}$",
                f"${f * 2}\\text{{ N}}$",
            ],
            explanation_zh=solution_zh,
            explanation_en=f"$P = {p_kw * 1000}$ W, so $F = P/v = {f}$ N. At constant velocity this balances the resistance.",
            misc_codes=("jp_si_area_vol_unit_err", "formula_misapplied", "domain_boundary_omitted"),
            steps_zh=(
                "第1步，先将牵引功率换成瓦。",
                "第2步，用一秒内的功和行驶距离反求牵引力。",
                "第3步，根据汽车的运动状态判断阻力大小。" + solution_zh,
            ),
        )
    solution_zh = (
        f"由功率公式 $P = Fv = {f}\\times {v} = {f * v}\\text{{ W}} = {p_kw}\\text{{ kW}}$。"
    )
    return kc_spec(
        stem_zh=f"汽车以 ${v}\\text{{ m/s}}$ 的速度在平直公路上匀速行驶，沿行驶方向的牵引力为 ${f}\\text{{ N}}$，则汽车牵引力的功率为：",
        stem_en=f"A car drives steadily at ${v}\\text{{ m/s}}$ with forward tractive force ${f}\\text{{ N}}$. Tractive power:",
        correct_zh=f"${p_kw}\\text{{ kW}}$",
        correct_en=f"${p_kw}\\text{{ kW}}$",
        distractors_zh=[
            f"${fmt_frac(Fraction(f, v))}\\text{{ kW}}$",
            f"${p_kw * 10}\\text{{ kW}}$",
            f"${f // 1000}\\text{{ kW}}$",
        ],
        distractors_en=[
            f"${fmt_frac(Fraction(f, v))}\\text{{ kW}}$",
            f"${p_kw * 10}\\text{{ kW}}$",
            f"${f // 1000}\\text{{ kW}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"$P = Fv = {f}\\times {v}\\text{{ W}} = {p_kw}\\text{{ kW}}$.",
        misc_codes=("formula_misapplied", "jp_si_area_vol_unit_err", "jp_power_vs_work_mix"),
        steps_zh=(
            "第1步，想象汽车按这个速度行驶一秒。",
            "第2步，求牵引力在这一秒内做的功。",
            "第3步，用做功快慢求功率，再把瓦换成千瓦。" + solution_zh,
        ),
    )


def _jp_m5_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    g_obj = rng.choice([300, 400])
    h = rng.choice([2, 3])
    f_pull = rng.choice([200, 250])
    w_use = g_obj * h
    w_tot = f_pull * (2 * h)
    eta = Fraction(w_use * 100, w_tot)
    if unseen:
        # Inclined plane mechanical efficiency!
        l_inc = 5
        f_inc = g_obj * h // l_inc + 40
        w_tot_inc = f_inc * l_inc
        eta_inc = Fraction(w_use * 100, w_tot_inc)
        solution_zh = f"有用功 $W_\\text{{有}} = Gh = {w_use}\\text{{ J}}$，总功 $W_\\text{{总}} = Fs = {w_tot_inc}\\text{{ J}}$，额外功 $W_\\text{{额}} = fs = {w_tot_inc - w_use}\\text{{ J}} \\implies f = 40\\text{{ N}}$，效率 $\\eta \\approx {float(eta_inc):.1f}\\%$。"
        return kc_spec(
            stem_zh=f"沿着长 $s = {l_inc}\\text{{ m}}$、高 $h = {h}\\text{{ m}}$ 的斜面，用平行斜面的拉力 $F = {f_inc}\\text{{ N}}$ 把重 ${g_obj}\\text{{ N}}$ 的木箱匀速拉到顶端（仅克服摩擦做额外功，效率用百分数表示，保留一位小数），则该斜面的机械效率及摩擦力大小为：",
            stem_en=f"A ${f_inc}\\text{{ N}}$ pull parallel to the ramp moves a ${g_obj}\\text{{ N}}$ crate up a ${l_inc}\\text{{ m}}$ long, ${h}\\text{{ m}}$ high ramp. At constant speed with friction as the only loss, find efficiency (percent to one decimal) and friction:",
            correct_zh=f"效率 ${float(eta_inc):.1f}\\%$，摩擦力 ${40}\\text{{ N}}$",
            correct_en=f"${float(eta_inc):.1f}\\%$, $40$ N",
            distractors_zh=[
                f"效率 ${float(eta_inc):.1f}\\%$，摩擦力 ${f_inc}\\text{{ N}}$",
                f"效率 ${100 - float(eta_inc):.1f}\\%$，摩擦力 ${40}\\text{{ N}}$",
                "效率 $100\\%$，摩擦力 $0\\text{ N}$",
            ],
            distractors_en=[
                f"${float(eta_inc):.1f}\\%$, ${f_inc}$ N",
                f"${100 - float(eta_inc):.1f}\\%$, $40$ N",
                "$100\\%$, $0$ N",
            ],
            explanation_zh=solution_zh,
            explanation_en=f"$W_\\text{{use}}={w_use}$ J, $W_\\text{{tot}}={w_tot_inc}$ J, $f=W_\\text{{extra}}/s=40$ N, so $\\eta= W_\\text{{use}}/W_\\text{{tot}} \\approx {float(eta_inc):.1f}\\%$.",
            misc_codes=(
                "domain_boundary_omitted",
                "jp_mech_efficiency_err",
                "jp_mech_energy_conserv_fric",
            ),
            steps_zh=(
                "第1步，用升高的高度算有用功，用沿斜面的距离算输入功。",
                "第2步，由两者之差找出用来克服摩擦的功。",
                "第3步，用斜面长度求摩擦力，并按要求把效率写成百分数。" + solution_zh,
            ),
        )
    solution_zh = f"有用功 $W_{{\\text{{有}}}} = Gh = {w_use}\\text{{ J}}$，总功 $W_{{\\text{{总}}}} = F(2h) = {w_tot}\\text{{ J}}$，故 $\\eta = \\frac{{{w_use}}}{{{w_tot}}} = {float(eta):g}\\%$。"
    return kc_spec(
        stem_zh=f"依据给定数据计算，允许出现没有额外功的理想极限。绳不可伸长。用 $n=2$ 段竖直绳承重的滑轮组将重 ${g_obj}\\text{{ N}}$ 的物体匀速提升 ${h}\\text{{ m}}$，绳端拉力 $F = {f_pull}\\text{{ N}}$，则滑轮组的机械效率为：",
        stem_en=f"Use the given data, allowing the ideal lossless limit. A pulley system with an inextensible rope and two vertical supporting strands steadily lifts ${g_obj}\\text{{ N}}$ by ${h}\\text{{ m}}$ using rope force $F={f_pull}\\text{{ N}}$. Mechanical efficiency:",
        correct_zh=f"${float(eta):g}\\%$",
        correct_en=f"${float(eta):g}\\%$",
        distractors_zh=[
            f"${float(Fraction(w_use * 100, f_pull * h)):g}\\%$",
            f"${100 - float(eta):g}\\%$",
            f"${float(eta / 2):g}\\%$",
        ],
        distractors_en=[
            f"${float(Fraction(w_use * 100, f_pull * h)):g}\\%$",
            f"${100 - float(eta):g}\\%$",
            f"${float(eta / 2):g}\\%$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"Useful work $Gh = {w_use}\\text{{ J}}$, total work $F(2h) = {w_tot}\\text{{ J}}$, so $\\eta = {float(eta):g}\\%$.",
        misc_codes=("jp_pulley_rope_n_count", "jp_mech_efficiency_err", "formula_misapplied"),
        steps_zh=(
            "第1步，确定直接承重的绳段数和绳端行程。",
            "第2步，计算物体升高时的有用功和绳端输入的总功。",
            "第3步，求两者之比并检查有无额外功。" + solution_zh,
        ),
    )


def _jp_m6_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        solution_zh = "互不影响、独立工作是并联（教室灯）；一断全断、互相影响是串联（该串彩灯）。"
        return kc_spec(
            stem_zh="只考虑简单的串联或并联，灯坏均指该灯断路。教室里一盏日光灯灯管坏了不亮时，同一开关控制的其他几盏日光灯依然正常发光；而圣诞彩灯中有一只小彩泡灯丝烧断后整串同时熄灭。这两种连接方式分别是：",
            stem_en="Assume simple series or parallel connections and open-circuit faults. One classroom tube fails while the others stay lit. One holiday bulb fails and the entire string goes out. How are the two sets wired?",
            correct_zh="教室日光灯为并联，该串小彩灯为串联",
            correct_en="Classroom lights are parallel; the holiday string is series",
            distractors_zh=[
                "教室日光灯为串联，该串小彩灯为并联",
                "两组灯内部都串联",
                "两组灯内部都并联",
            ],
            distractors_en=["Classroom series, holiday parallel", "Both series", "Both parallel"],
            explanation_zh=solution_zh,
            explanation_en="Independent operation indicates parallel; single failure breaking all indicates series.",
            misc_codes=(
                "jp_series_parallel_id_err",
                "domain_boundary_omitted",
                "converse_confusion",
            ),
            steps_zh=(
                "第1步，分别画一个开关控制多盏灯的两种电路。",
                "第2步，在每张图上断开一只灯，观察其余灯的电流路径。",
                "第3步，把两幅图的结果与教室和灯串的现象逐一对应。" + solution_zh,
            ),
        )
    solution_zh = "并联电路各支路两端电压相等且互不影响；串联电路一处断开则全部熄灭。"
    return kc_spec(
        stem_zh="在一个由恒压电源、理想导线和两盏灯组成的电路中，灯泡 $L_1, L_2$ 规格不同且同时发光。在模拟中拧下 $L_1$ 后 $L_2$ 依然正常发光且亮度不变，对原电路的判断正确的是：",
        stem_en="In a simulation with a constant-voltage supply and ideal wires, two distinct bulbs $L_1$ and $L_2$ are lit in a circuit. Unscrewing $L_1$ leaves $L_2$ glowing at unchanged brightness. Which describes the original circuit?",
        correct_zh="两灯并联",
        correct_en="Parallel",
        distractors_zh=["两灯串联", "电源两极被导线直接连通", "电源供电的干路已经断开"],
        distractors_en=[
            "Series",
            "Short circuit across the battery",
            "Open circuit on the main branch",
        ],
        explanation_zh=solution_zh,
        explanation_en="Parallel branches share supply voltage independently; in series, removing one bulb opens the whole circuit.",
        misc_codes=(
            "jp_series_parallel_id_err",
            "jp_short_open_state_mix",
            "jp_circuit_fault_open_short",
        ),
        steps_zh=(
            "第1步，先确认两盏灯最初都能发光。",
            "第2步，将拧下的一盏灯看成从原接线处断开。",
            "第3步，检查剩下的灯泡与电源之间是否有完整通路。" + solution_zh,
        ),
    )


def _jp_m6_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    r1 = rng.choice([3, 6])
    r2 = rng.choice([9, 12])
    u = rng.choice([12, 18, 24])
    i_val = Fraction(u, r1 + r2)
    u1 = i_val * r1
    if unseen:
        # Inverse solve: given R1, U1, and U_total in series, find R2!
        solution_zh = f"串联电路 $U_2 = U - U_1 = {fmt_frac(u - u1)}\\text{{ V}}$，电流 $I = U_1 / R_1 = {fmt_frac(i_val)}\\text{{ A}}$，故 $R_2 = U_2 / I = {r2}\\,\\Omega$。"
        return kc_spec(
            stem_zh=f"将定值电阻 $R_1 = {r1}\\,\\Omega$ 与未知电阻 $R_2$ 串联接在 ${u}\\text{{ V}}$ 电源两端，测得 $R_1$ 两端电压 $U_1 = {fmt_frac(u1)}\\text{{ V}}$，则 $R_2$ 的阻值为：",
            stem_en=f"$R_1={r1}\\,\\Omega$ and $R_2$ are in series across ${u}\\text{{ V}}$, with $U_1={fmt_frac(u1)}\\text{{ V}}$. Find $R_2$:",
            correct_zh=f"${r2}\\,\\Omega$",
            correct_en=f"${r2}\\,\\Omega$",
            distractors_zh=[
                f"${r1}\\,\\Omega$",
                f"${r1 + r2}\\,\\Omega$",
                f"${fmt_frac(Fraction(r1 * r1, r2))}\\,\\Omega$",
            ],
            distractors_en=[
                f"${r1}\\,\\Omega$",
                f"${r1 + r2}\\,\\Omega$",
                f"${fmt_frac(Fraction(r1 * r1, r2))}\\,\\Omega$",
            ],
            explanation_zh=solution_zh,
            explanation_en=f"$U_2 = {fmt_frac(u - u1)}$ V, $I = {fmt_frac(i_val)}$ A, so $R_2 = {r2}\\,\\Omega$.",
            misc_codes=("domain_boundary_omitted", "jp_ohm_local_mismatch", "formula_misapplied"),
            steps_zh=(
                "第1步，用已知电阻和它两端的电压确定电流。",
                "第2步，找出未知电阻两端的电压。",
                "第3步，反求未知电阻，再用总电压和电流核对总阻值。" + solution_zh,
            ),
        )
    solution_zh = f"串联总电阻 $R = {r1 + r2}\\,\\Omega$，电流 $I = \\frac{{{u}}}{{{r1 + r2}}}\\text{{ A}}$，故 $U_1 = I R_1 = {fmt_frac(u1)}\\text{{ V}}$。"
    return kc_spec(
        stem_zh=f"将 $R_1 = {r1}\\,\\Omega$ 与 $R_2 = {r2}\\,\\Omega$ 串联在 ${u}\\text{{ V}}$ 电源两端，则 $R_1$ 两端的电压 $U_1$ 为：",
        stem_en=f"$R_1={r1}\\,\\Omega$ and $R_2={r2}\\,\\Omega$ are in series across ${u}\\text{{ V}}$. Voltage across $R_1$:",
        correct_zh=f"${fmt_frac(u1)}\\text{{ V}}$",
        correct_en=f"${fmt_frac(u1)}\\text{{ V}}$",
        distractors_zh=[
            f"${u}\\text{{ V}}$",
            f"${fmt_frac(u - u1)}\\text{{ V}}$",
            f"${fmt_frac(Fraction(u, r1))}\\text{{ V}}$",
        ],
        distractors_en=[
            f"${u}\\text{{ V}}$",
            f"${fmt_frac(u - u1)}\\text{{ V}}$",
            f"${fmt_frac(Fraction(u, r1))}\\text{{ V}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"Series current $I = {u}/({r1}+{r2})\\text{{ A}}$, so $U_1 = I R_1 = {fmt_frac(u1)}\\text{{ V}}$.",
        misc_codes=("jp_series_parallel_id_err", "jp_ohm_local_mismatch", "formula_misapplied"),
        steps_zh=(
            "第1步，判断两个电阻的连接方式。",
            "第2步，用电源电压和总电阻求回路电流。",
            "第3步，只选第一个电阻的阻值求它的分压。" + solution_zh,
        ),
    )


def _jp_m6_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    r1, r2 = rng.choice([(3, 6), (4, 12), (6, 12), (4, 6)])
    req = Fraction(r1 * r2, r1 + r2)
    if unseen:
        # Parallel branches across voltage U: find total current!
        u = rng.choice([12, 24])
        i_tot = Fraction(u, req)
        solution_zh = f"并联各支路电压均为 ${u}\\text{{ V}}$，支路电流 $I_1={fmt_frac(Fraction(u, r1))}\\text{{ A}},\\ I_2={fmt_frac(Fraction(u, r2))}\\text{{ A}}$，干路总电流 $I_\\text{{总}} = I_1+I_2 = {fmt_frac(i_tot)}\\text{{ A}}$。"
        return kc_spec(
            stem_zh=f"把 $R_1 = {r1}\\,\\Omega$ 和 $R_2 = {r2}\\,\\Omega$ 并联在 ${u}\\text{{ V}}$ 电源两端，干路总电流 $I_\\text{{总}}$ 为：",
            stem_en=f"$R_1={r1}\\,\\Omega$ and $R_2={r2}\\,\\Omega$ are in parallel across ${u}\\text{{ V}}$. Find total current:",
            correct_zh=f"${fmt_frac(i_tot)}\\text{{ A}}$",
            correct_en=f"${fmt_frac(i_tot)}\\text{{ A}}$",
            distractors_zh=[
                f"${fmt_frac(Fraction(u, r1 + r2))}\\text{{ A}}$",
                f"${fmt_frac(Fraction(u, r1))}\\text{{ A}}$",
                f"${fmt_frac(Fraction(u, r2))}\\text{{ A}}$",
            ],
            distractors_en=[
                f"${fmt_frac(Fraction(u, r1 + r2))}\\text{{ A}}$",
                f"${fmt_frac(Fraction(u, r1))}\\text{{ A}}$",
                f"${fmt_frac(Fraction(u, r2))}\\text{{ A}}$",
            ],
            explanation_zh=solution_zh,
            explanation_en=f"Parallel branches share ${u}$ V; $I_\\text{{total}} = U/R_1 + U/R_2 = {fmt_frac(i_tot)}$ A.",
            misc_codes=(
                "jp_parallel_r_sum_trap",
                "jp_ohm_local_mismatch",
                "jp_series_parallel_id_err",
            ),
            steps_zh=(
                "第1步，把每个电阻两端的电压标在电路图上。",
                "第2步，先分别求两支路中的电流。",
                "第3步，在汇合处检查电流方向，再求干路总电流。" + solution_zh,
            ),
        )
    solution_zh = f"并联总电阻满足 $\\frac{{1}}{{R}} = \\frac{{1}}{{{r1}}} + \\frac{{1}}{{{r2}}}$，解得 $R = \\frac{{{r1}\\times {r2}}}{{{r1}+{r2}}} = {fmt_frac(req)}\\,\\Omega$。"
    return kc_spec(
        stem_zh=f"将 $R_1 = {r1}\\,\\Omega$ 与 $R_2 = {r2}\\,\\Omega$ 两个电阻并联，其等效总电阻为：",
        stem_en=f"Two resistors $R_1={r1}\\,\\Omega$ and $R_2={r2}\\,\\Omega$ are in parallel. Equivalent resistance:",
        correct_zh=f"${fmt_frac(req)}\\,\\Omega$",
        correct_en=f"${fmt_frac(req)}\\,\\Omega$",
        distractors_zh=[
            f"${r1 + r2}\\,\\Omega$",
            f"${fmt_frac(Fraction(r1 + r2, r1 * r2))}\\,\\Omega$",
            f"${abs(r1 - r2) or 1}\\,\\Omega$",
        ],
        distractors_en=[
            f"${r1 + r2}\\,\\Omega$",
            f"${fmt_frac(Fraction(r1 + r2, r1 * r2))}\\,\\Omega$",
            f"${abs(r1 - r2) or 1}\\,\\Omega$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"Parallel equivalent $R = \\frac{{R_1 R_2}}{{R_1 + R_2}} = {fmt_frac(req)}\\,\\Omega$.",
        misc_codes=("jp_parallel_r_sum_trap", "formula_misapplied", "domain_boundary_omitted"),
        steps_zh=(
            "第1步，假想在并联组合两端接一个电源。",
            "第2步，分别计算支路电流并考虑干路电流。",
            "第3步，用同样的电压和总电流求等效电阻，检查它与各支路电阻的大小关系。" + solution_zh,
        ),
    )


def _jp_m6_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        # Parallel rheostat! R1 fixed in parallel with variable R2: sliding R2 larger leaves I1 and V unchanged, decreases I2 and I_total!
        solution_zh = "并联电路各支路互不影响且电压恒为电源电压，故 $R_1$ 支路电流 $I_1 = U/R_1$ 不变；$R_2$ 增大使 $I_2 = U/R_2$ 变小，故干路电流 $I_1+I_2$ 变小。"
        return kc_spec(
            stem_zh="电表理想，电源电压恒定且非零，各电阻接入阻值均为正，定值电阻 $R_1$ 与滑动变阻器 $R_2$ 并联，电流表 $A_1$ 测 $R_1$ 支路、$A_\\text{总}$ 测干路总电流。当滑片移动使 $R_2$ 接入阻值变大时：",
            stem_en="With ideal meters and positive resistances, fixed $R_1$ and variable $R_2$ are in parallel across a constant nonzero voltage. As $R_2$ increases, how do the ammeter on the fixed branch $A_1$ and the main ammeter $A_\\text{tot}$ read?",
            correct_zh="$A_1$ 示数不变，干路总电流 $A_\\text{总}$ 示数变小",
            correct_en="$A_1$ unchanged; total current decreases",
            distractors_zh=[
                "$A_1$ 示数变大，$A_\\text{总}$ 示数变小",
                "$A_1$ 示数变小，$A_\\text{总}$ 示数变小",
                "$A_1$ 示数不变，$A_\\text{总}$ 示数变大",
            ],
            distractors_en=[
                "A1 increases, total decreases",
                "Both decrease",
                "A1 unchanged, total increases",
            ],
            explanation_zh=solution_zh,
            explanation_en="Parallel branches share constant voltage $U$: $I_1$ stays constant while $I_2$ drops, lowering total current.",
            misc_codes=(
                "jp_ohm_local_mismatch",
                "jp_series_parallel_id_err",
                "jp_rheostat_slide_dir_err",
            ),
            steps_zh=(
                "第1步，分清支路电流表与干路电流表。",
                "第2步，考虑每个电阻两端电压的变化，再分别判断两支路电流。",
                "第3步，把两支电流的变化与干路示数联系起来。" + solution_zh,
            ),
        )
    solution_zh = "总电阻增大导致总电流 $I$ 减小；$R_1$ 两端电压 $U_1=IR_1$ 减小，故 $U_2 = U - U_1$ 增大（串联分压）。"
    return kc_spec(
        stem_zh="电表理想，电源电压恒定且非零，各电阻接入阻值均为正，定值电阻 $R_1$ 与滑动变阻器 $R_2$ 串联，电流表测回路电流，电压表测 $R_2$ 两端电压。当滑片移动使 $R_2$ 接入阻值变大时：",
        stem_en="With ideal meters and positive resistances, in a series circuit with fixed $R_1$ and variable $R_2$ across a constant nonzero voltage, if $R_2$ increases, what happens to $I$ and $V_{R2}$?",
        correct_zh="电流表示数变小，电压表示数变大",
        correct_en="Current decreases, voltage across $R_2$ increases",
        distractors_zh=[
            "电流表示数变大，电压表示数变小",
            "电流表示数变小，电压表示数变小",
            "电流表示数不变，电压表示数变大",
        ],
        distractors_en=[
            "Current increases, voltage across $R_2$ decreases",
            "Both current and voltage across $R_2$ decrease",
            "Current stays constant, voltage across $R_2$ increases",
        ],
        explanation_zh=solution_zh,
        explanation_en="Larger $R_2$ lowers $I$ and $U_1=IR_1$, so $U_2 = U - U_1$ increases.",
        misc_codes=(
            "jp_rheostat_slide_dir_err",
            "jp_ohm_local_mismatch",
            "domain_boundary_omitted",
        ),
        steps_zh=(
            "第1步，弄清电压表跨接在哪个元件两端。",
            "第2步，从总电阻变化判断电路电流及定值电阻分压。",
            "第3步，用电源电压检查另一个元件的分压如何变化。" + solution_zh,
        ),
    )


def _jp_m7_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    p_kw = rng.choice([1, 2])
    t_h = rng.choice([2, 3, 5])
    kwh = p_kw * t_h
    mj = kwh * 3.6
    if unseen:
        # Energy meter rev/kWh! 3000 r/(kW*h) -> N revs -> kWh -> Power!
        n_revs = rng.choice([150, 300, 600])
        t_min = rng.choice([6, 10, 12])
        # kWh = n_revs / 3000; t_h = t_min / 60; P_kw = (n_revs / 3000) / (t_min / 60) -> W = * 1000
        p_w = int(round((n_revs / 3000) / (t_min / 60) * 1000))
        solution_zh = f"消耗电能 $W = \\frac{{{n_revs}}}{{3000}}\\text{{ kW}}\\cdot\\text{{h}}$，时间 $t = \\frac{{{t_min}}}{{60}}\\text{{ h}}$，故 $P = W/t = {p_w / 1000:g}\\text{{ kW}} = {p_w}\\text{{ W}}$。"
        return kc_spec(
            stem_zh=f"电能表表盘标有「$3000\\text{{ r/(kW}}\\cdot\\text{{h)}}$」，只让某用电器单独工作 ${t_min}\\text{{ min}}$，观察到电能表转盘转过了 ${n_revs}$ 转，则该用电器在这段时间的平均电功率为：",
            stem_en=f"An energy meter ($3000\\text{{ r/kWh}}$) spins ${n_revs}$ revs in ${t_min}\\text{{ min}}$ for one appliance. Find its average power in W:",
            correct_zh=f"${p_w}\\text{{ W}}$",
            correct_en=f"${p_w}\\text{{ W}}$",
            distractors_zh=[
                f"${p_w // 10}\\text{{ W}}$",
                f"${p_w * 2}\\text{{ W}}$",
                f"${n_revs * t_min}\\text{{ W}}$",
            ],
            distractors_en=[
                f"${p_w // 10}\\text{{ W}}$",
                f"${p_w * 2}\\text{{ W}}$",
                f"${n_revs * t_min}\\text{{ W}}$",
            ],
            explanation_zh=solution_zh,
            explanation_en=f"$W = {n_revs}/3000$ kWh over $t = {t_min}/60$ h gives $P = {p_w}$ W.",
            misc_codes=("jp_si_area_vol_unit_err", "jp_power_vs_work_mix", "formula_misapplied"),
            steps_zh=(
                "第1步，根据电表常数求这些转数对应的电能。",
                "第2步，把工作时间由分钟化成小时。",
                "第3步，用实际消耗的电能除以时长，并把功率写成瓦。" + solution_zh,
            ),
        )
    solution_zh = f"消耗电能 $W = Pt = {p_kw}\\times {t_h} = {kwh}\\text{{ kW}}\\cdot\\text{{h}}$。由 $1\\text{{ kW}}\\cdot\\text{{h}}=3.6\\times 10^6\\text{{ J}}$ 得 ${mj:g}\\times 10^6\\text{{ J}}$。"
    return kc_spec(
        stem_zh=f"某恒功率电热器额定功率为 ${p_kw}\\text{{ kW}}$，正常工作 ${t_h}\\text{{ h}}$ 消耗的电能换算为焦耳是：",
        stem_en=f"A ${p_kw}\\text{{ kW}}$ electric heater operates at rated power for ${t_h}\\text{{ h}}$. Energy consumed in joules:",
        correct_zh=f"${mj:g}\\times 10^6\\text{{ J}}$",
        correct_en=f"${mj:g}\\times 10^6\\text{{ J}}$",
        distractors_zh=[
            f"${kwh}\\times 10^3\\text{{ J}}$",
            f"${kwh * 60}\\times 10^3\\text{{ J}}$",
            f"${mj * 10:g}\\times 10^6\\text{{ J}}$",
        ],
        distractors_en=[
            f"${kwh}\\times 10^3\\text{{ J}}$",
            f"${kwh * 60}\\times 10^3\\text{{ J}}$",
            f"${mj * 10:g}\\times 10^6\\text{{ J}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"$W = {p_kw}\\times {t_h} = {kwh}\\text{{ kWh}} = {kwh}\\times 3.6\\times 10^6\\text{{ J}} = {mj:g}\\times 10^6\\text{{ J}}$.",
        misc_codes=("jp_power_vs_work_mix", "formula_misapplied", "jp_si_area_vol_unit_err"),
        steps_zh=(
            "第1步，确认工作时的实际功率和持续时间。",
            "第2步，先求以千瓦时计的电能。",
            "第3步，把功率和时间分别换成瓦和秒，交叉核对焦耳数。" + solution_zh,
        ),
    )


def _jp_m7_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    p_rated = rng.choice([40, 60, 100])
    p_actual = p_rated // 4
    if unseen:
        # Series connection of two identical rated bulbs across 220V -> each gets 110V -> total power = P_rated / 2 (each gets P_rated / 4)!
        solution_zh = f"两相同灯泡串联分压各得 $110\\text{{ V}}$，每盏功率变为 ${p_actual}\\text{{ W}}$，故总功率为 $2\\times {p_actual} = {p_rated // 2}\\text{{ W}}$（也可由 $R_\\text{{总}}=2R$ 知 $P_\\text{{总}}=P_\\text{{额}}/2$）。"
        return kc_spec(
            stem_zh=f"在仿真电路中，将两个完全相同、均标有「$220\\text{{ V}}\\; {p_rated}\\text{{ W}}$」的灯泡串联接在 $220\\text{{ V}}$ 家庭电路中（不计温度对电阻的影响），则两灯串联后的总功率是：",
            stem_en=f"In a simulation, two identical constant-resistance $220\\text{{ V}}, {p_rated}\\text{{ W}}$ bulbs are connected in series across $220\\text{{ V}}$. Total power:",
            correct_zh=f"${p_rated // 2}\\text{{ W}}$",
            correct_en=f"${p_rated // 2}\\text{{ W}}$",
            distractors_zh=[
                f"${p_rated * 2}\\text{{ W}}$",
                f"${p_rated}\\text{{ W}}$",
                f"${p_actual}\\text{{ W}}$",
            ],
            distractors_en=[
                f"${p_rated * 2}\\text{{ W}}$",
                f"${p_rated}\\text{{ W}}$",
                f"${p_actual}\\text{{ W}}$",
            ],
            explanation_zh=solution_zh,
            explanation_en=f"Each bulb gets 110 V ($P_\\text{{each}} = {p_actual}$ W), so total series power is ${p_rated // 2}$ W.",
            misc_codes=(
                "jp_series_parallel_id_err",
                "jp_rated_actual_bright_err",
                "jp_ohm_local_mismatch",
            ),
            steps_zh=(
                "第1步，只研究一盏灯，找出它与另一盏灯的阻值关系。",
                "第2步，由串联分压判断它的实际电压。",
                "第3步，由单灯功率求两灯的总功率，再用等效电阻核对。" + solution_zh,
            ),
        )
    solution_zh = f"电阻 $R$ 恒定时 $P = U^2/R$ 与电压平方成正比，电压减半则实际功率变为原来的 $1/4$，即 ${p_rated}/4 = {p_actual}\\text{{ W}}$。"
    return kc_spec(
        stem_zh=f"标有「$220\\text{{ V}}\\; {p_rated}\\text{{ W}}$」的白炽灯在仿真中（忽略灯丝电阻随温度变化），接在 $110\\text{{ V}}$ 电路中实际电功率为：",
        stem_en=f"In a simulation, a bulb rated $220\\text{{ V}}, {p_rated}\\text{{ W}}$ (constant resistance) is connected to $110\\text{{ V}}$. Actual power:",
        correct_zh=f"${p_actual}\\text{{ W}}$",
        correct_en=f"${p_actual}\\text{{ W}}$",
        distractors_zh=[
            f"${p_rated // 2}\\text{{ W}}$",
            f"${p_rated}\\text{{ W}}$",
            f"${p_rated / 8:g}\\text{{ W}}$",
        ],
        distractors_en=[
            f"${p_rated // 2}\\text{{ W}}$",
            f"${p_rated}\\text{{ W}}$",
            f"${p_rated / 8:g}\\text{{ W}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"With fixed $R$, $P = U^2/R$: halving voltage reduces power to $1/4$ of ${p_rated}\\text{{ W}}$, which is ${p_actual}\\text{{ W}}$.",
        misc_codes=("formula_misapplied", "jp_rated_actual_bright_err", "jp_power_series_parallel"),
        steps_zh=(
            "第1步，比较实际电压与铭牌电压，注意电阻模型。",
            "第2步，从电压变化推断电流按什么比例改变。",
            "第3步，分别把两种工作状态的电压和电流相乘，比较实际功率。" + solution_zh,
        ),
    )


def _jp_m7_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        u_rat = rng.choice([2.5, 3.8])
        u_now = round(u_rat - 0.5, 1)
        solution_zh = f"当前灯泡电压 ${u_now}\\text{{ V}}$ 低于额定电压 ${u_rat}\\text{{ V}}$，需减小滑动变阻器分压，即减小变阻器接入阻值使总电流增大。"
        return kc_spec(
            stem_zh=f"在“伏安法测小灯泡额定功率”实验中，电源电压恒定且足够，电表理想，灯与变阻器串联，电压表并联在灯两端。小灯泡额定电压为 ${u_rat}\\text{{ V}}$。闭合开关后发现电压表示数仅为 ${u_now}\\text{{ V}}$，为了测出其额定功率，滑动变阻器的接入阻值应怎样调节，理由是什么？",
            stem_en=f"Ideal meters and a constant, adequate supply are used. Across a ${u_rat}\\text{{ V}}$ bulb, the voltmeter reads ${u_now}\\text{{ V}}$. How should the series rheostat be adjusted?",
            correct_zh=f"调小滑动变阻器接入电阻，增大电流使灯泡电压升至 ${u_rat}\\text{{ V}}$",
            correct_en=f"Decrease rheostat resistance to raise bulb voltage to ${u_rat}\\text{{ V}}$",
            distractors_zh=[
                "调大滑动变阻器接入电阻，让更多电压分给灯泡",
                f"直接用 ${u_now}\\text{{ V}}$ 乘此时电流当作额定功率",
                "把小灯泡换成定值电阻后取三次功率平均值",
            ],
            distractors_en=[
                "Increase rheostat resistance to raise the lamp voltage",
                f"Use {u_now} V times the present current as the rated power",
                "Replace the lamp by a fixed resistor and average three power readings",
            ],
            explanation_zh=solution_zh,
            explanation_en=f"To raise bulb voltage from {u_now} V to {u_rat} V, reduce rheostat resistance in the series divider.",
            misc_codes=(
                "jp_rheostat_slide_dir_err",
                "jp_rated_actual_bright_err",
                "jp_ctrl_var_uncontrolled",
            ),
            steps_zh=(
                "第1步，先比较电压表示数与灯泡额定电压。",
                "第2步，想一想应怎样改变变阻器分到的电压。",
                "第3步，沿串联回路检查电流随接入电阻的变化方向。" + solution_zh,
            ),
        )
    solution_zh = "额定功率是特定电压（额定电压）下的功率，不可对不同电压下的实际功率取平均值；直接读 $U, I$ 用 $P=UI$ 计算。"
    return kc_spec(
        stem_zh="在“测量小灯泡电功率”的实验中，电表理想，灯与变阻器和电流表串联，电压表测灯两端电压。当调节滑动变阻器使电压表示数等于灯泡额定电压时，需要记录的数据及计算式是：",
        stem_en="An ideal ammeter is in series with the bulb and an ideal voltmeter is connected across it. To find the rated power when the voltage reaches $U_{\\text{rated}}$, what do you record and compute?",
        correct_zh="记录此时电流表示数 $I$，按 $P_{\\text{额}} = U_{\\text{额}} I$ 计算额定功率",
        correct_en="Record current $I$ and compute $P_{\\text{rated}} = U_{\\text{rated}} I$",
        distractors_zh=[
            "取三次不同电压下测得的电功率求算术平均值作为额定功率",
            "断开开关直接用万用表测冷态电阻代替热态工作电阻",
            "按 $P = I^2 R$ 计算时应把电流表示数直接平方再乘电压",
        ],
        distractors_en=[
            "Average powers measured across three different voltages",
            "Use cold filament resistance instead of measuring current",
            "Square the current reading and multiply by voltage",
        ],
        explanation_zh=solution_zh,
        explanation_en="Rated power is defined specifically at $U_{\\text{rated}}$ (never average across voltages) via $P=UI$.",
        misc_codes=("jp_rated_actual_bright_err", "domain_boundary_omitted", "formula_misapplied"),
        steps_zh=(
            "第1步，确认电压表测的是哪个元件。",
            "第2步，想一想在哪一种工作状态下测得的是额定功率。",
            "第3步，从同一时刻的两只表中选出相应读数并检查功率单位。" + solution_zh,
        ),
    )


def _jp_m7_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    i_val = rng.choice([2, 3])
    r_val = rng.choice([5, 10])
    t_s = rng.choice([10, 20])
    q_j = i_val * i_val * r_val * t_s
    if unseen:
        # Non-pure-resistor motor: compare UI t vs I^2 R t!
        u_mot = 12
        r_mot = 2
        i_mot = 2
        t_mot = 10
        w_tot = u_mot * i_mot * t_mot
        q_heat = i_mot * i_mot * r_mot * t_mot
        solution_zh = f"电动机是非纯电阻用电器，消耗总电能用 $W = UIt = {w_tot}\\text{{ J}}$，线圈发热可直接用焦耳定律 $Q = I^2Rt = {q_heat}\\text{{ J}}$（不可用 $U^2t/R$）。"
        return kc_spec(
            stem_zh=f"某直流电动机线圈电阻 $R = {r_mot}\\,\\Omega$，接在 $U = {u_mot}\\text{{ V}}$ 电源上稳定转动，电流恒为 $I = {i_mot}\\text{{ A}}$，通电 ${t_mot}\\text{{ s}}$ 线圈产生的热量与消耗的总电能分别是：",
            stem_en=f"A DC motor ($R={r_mot}\\,\\Omega$) runs at $U={u_mot}\\text{{ V}}, I={i_mot}\\text{{ A}}$ for ${t_mot}\\text{{ s}}$. Find coil heat and total electrical energy:",
            correct_zh=f"产热 ${q_heat}\\text{{ J}}$，总电能 ${w_tot}\\text{{ J}}$",
            correct_en=f"Heat ${q_heat}\\text{{ J}}$, total energy ${w_tot}\\text{{ J}}$",
            distractors_zh=[
                f"产热 ${w_tot}\\text{{ J}}$，总电能 ${w_tot}\\text{{ J}}$",
                f"产热 ${q_heat}\\text{{ J}}$，总电能 ${q_heat}\\text{{ J}}$",
                f"产热 ${u_mot * u_mot * t_mot // r_mot}\\text{{ J}}$，总电能 ${w_tot}\\text{{ J}}$",
            ],
            distractors_en=[
                f"Heat ${w_tot}\\text{{ J}}$, total energy ${w_tot}\\text{{ J}}$",
                f"Heat ${q_heat}\\text{{ J}}$, total energy ${q_heat}\\text{{ J}}$",
                f"Heat ${u_mot * u_mot * t_mot // r_mot}\\text{{ J}}$, total energy ${w_tot}\\text{{ J}}$",
            ],
            explanation_zh=solution_zh,
            explanation_en=f"For the running motor, $W=UIt={w_tot}$ J while $Q=I^2Rt={q_heat}$ J (do not use $U^2t/R$).",
            misc_codes=(
                "jp_joule_non_pure_r_err",
                "domain_boundary_omitted",
                "jp_ohm_local_mismatch",
            ),
            steps_zh=(
                "第1步，分别标出电动机两端电压和线圈电阻。",
                "第2步，区分输入电功率和线圈发热功率。",
                "第3步，用能量守恒检查还应有多少能量用于机械输出和其他损耗。" + solution_zh,
            ),
        )
    solution_zh = (
        f"由焦耳定律 $Q = I^2 R t = {i_val}^2 \\times {r_val} \\times {t_s} = {q_j}\\text{{ J}}$。"
    )
    return kc_spec(
        stem_zh=f"通过阻值为 ${r_val}\\,\\Omega$ 的定值电阻电流为 ${i_val}\\text{{ A}}$，通电 ${t_s}\\text{{ s}}$ 产生的焦耳热 $Q$ 为：",
        stem_en=f"Current ${i_val}\\text{{ A}}$ flows through $R={r_val}\\,\\Omega$ for ${t_s}\\text{{ s}}$. Heat generated:",
        correct_zh=f"${q_j}\\text{{ J}}$",
        correct_en=f"${q_j}\\text{{ J}}$",
        distractors_zh=[
            f"${i_val * r_val * t_s}\\text{{ J}}$",
            f"${i_val * i_val * r_val}\\text{{ J}}$",
            f"${q_j * 2}\\text{{ J}}$",
        ],
        distractors_en=[
            f"${i_val * r_val * t_s}\\text{{ J}}$",
            f"${i_val * i_val * r_val}\\text{{ J}}$",
            f"${q_j * 2}\\text{{ J}}$",
        ],
        explanation_zh=solution_zh,
        explanation_en=f"By Joule's law, $Q = I^2 R t = {i_val}^2 \\times {r_val} \\times {t_s} = {q_j}\\text{{ J}}$.",
        misc_codes=("formula_misapplied", "jp_power_vs_work_mix", "domain_boundary_omitted"),
        steps_zh=(
            "第1步，辨认电路元件和给定的电流、阻值与通电时间。",
            "第2步，用同一电阻上的电流和电阻求热功率。",
            "第3步，把每秒发热量与通电时间联系起来，检查单位。" + solution_zh,
        ),
    )


def _jp_m7_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        solution_zh = "指示器本身失效也可能造成不发光。单次没有指示不能证明无电。学生不操作市电，不接触可疑导体。"
        return kc_spec(
            stem_zh="在家庭电路安全课的模拟记录中，某测点的氖管试电笔没有发光。仅凭这项观察，可以得出什么结论？",
            stem_en="In a household safety simulation a neon test pen stays dark at one point. What can be concluded from this observation alone?",
            correct_zh="无法据此确认已断电，应远离并交由专业人员核查",
            correct_en="It does not establish isolation. Keep clear and have a qualified person check.",
            distractors_zh=[
                "足以证明该点只能是零线",
                "足以证明整个支路已经断电",
                "可以断定支路内没有短路或漏电故障",
            ],
            distractors_en=[
                "The point must be neutral",
                "The entire branch is isolated",
                "The branch has neither a short circuit nor leakage",
            ],
            explanation_zh=solution_zh,
            explanation_en="A faulty indicator can stay dark even in the presence of voltage. Students should avoid contact and leave mains testing to qualified personnel.",
            misc_codes=(
                "jp_house_circuit_safe_err",
                "domain_boundary_omitted",
                "jp_circuit_fault_open_short",
            ),
            steps_zh=(
                "第1步，区分观察到的现象和由此作出的推断。",
                "第2步，想一想指示器本身是否可能失效。",
                "第3步，检验一处的单次观察能否说明整个支路的安全状态。" + solution_zh,
            ),
        )
    solution_zh = "单极开关应控制火线。关灯不等于验明无电，学生不得操作市电。正对常见单相三孔插座面板为“左零右火上接地”，绝不可用铜丝代保险丝。不得徒手接触可能仍带电的人或物。"
    return kc_spec(
        stem_zh="只作纸面辨析，学生不得操作市电。以中国大陆常见单相家庭电路为例，以下哪项符合安全原则？",
        stem_en="Paper exercise only. Students must never work on mains circuits. Which statement is safe and correct for a typical single-phase home in mainland China?",
        correct_zh="控制电灯的单极开关应串联在火线与灯泡之间",
        correct_en="A single-pole light switch belongs on the live wire in series with the lamp",
        distractors_zh=[
            "正对三孔插座面板时应是左火右零上接地",
            "保险丝熔断后可用铜丝临时替代恢复供电",
            "发现有人触电应立即用手将其拉开脱离电源",
        ],
        distractors_en=[
            "Live on the left, neutral on the right and earth at the top, facing the socket",
            "Copper wire is a safe temporary substitute for a blown fuse",
            "It is safe to pull someone away from a live wire with bare hands",
        ],
        explanation_zh=solution_zh,
        explanation_en="Placing the switch on the live wire is required. Switching off is no proof of isolation. Facing this type of socket, neutral is on the left, live on the right, and protective earth at the top. Never bypass a fuse or touch someone who may still be in contact with electricity.",
        misc_codes=("jp_house_circuit_safe_err", "domain_boundary_omitted", "converse_confusion"),
        steps_zh=(
            "第1步，只在纸面图上区分火线、零线和保护地线。",
            "第2步，思考保护装置发挥作用需要什么条件。",
            "第3步，判断哪些说法会让人接触可能带电的部分，切勿实际操作。" + solution_zh,
        ),
    )


def _jp_m8_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        solution_zh = "右手大拇指指向右端 N 极，弯曲的四指在正面指向下方，这就是正面电流方向。管内中央的磁场沿轴线由 S 极端指向 N 极端。"
        return kc_spec(
            stem_zh="正视轴线水平、密绕的通电螺线管，忽略螺距，已知它的右端为 N 极、左端为 S 极，若用右手握住该螺线管使大拇指指向右端，则靠近观察者的正面中央导线上电流方向及管内磁感线方向分别是：",
            stem_en="Viewed from the front, a horizontal tightly wound solenoid has N pole on the right and S on the left. Pointing the right thumb right gives the current on the near side (neglect pitch) and internal field direction:",
            correct_zh="正面电流方向向下，管内磁感线从左（S）指向右（N）",
            correct_en="Front current downward; internal field lines run S to N",
            distractors_zh=[
                "正面电流方向向上，管内磁感线从左指向右",
                "正面电流方向向下，管内磁感线从右（N）指向左（S）",
                "正面电流方向向上，管内磁感线从右指向左",
            ],
            distractors_en=[
                "Front current up, internal field to the right",
                "Front current down, internal field to the left",
                "Front current up, internal field to the left",
            ],
            explanation_zh=solution_zh,
            explanation_en="With the right thumb pointing right, the curled fingers point down on the near side. The central field points along the axis from the south end to the north end.",
            misc_codes=(
                "jp_ampere_right_hand_err",
                "jp_mag_field_line_geomag_err",
                "sign_inversion",
            ),
            steps_zh=(
                "第1步，将螺线管轴线画成水平，标明靠近观察者的一侧。",
                "第2步，用右手四指沿绕线方向弯曲，观察正面四指指向。",
                "第3步，在管内中央画出沿管轴的磁场箭头，核对它指向哪一端。" + solution_zh,
            ),
        )
    solution_zh = "右手握住螺线管，四指顺电流环绕方向，大拇指所指端即内部磁感线穿出的 N 极。"
    return kc_spec(
        stem_zh="使用右手螺旋定则（安培定则）判断通电螺线管极性时，四指弯曲指向电流方向，则大拇指指向：",
        stem_en="In the right-hand grip rule for a solenoid, fingers curl along current direction; the thumb points toward:",
        correct_zh="通电螺线管的 N 极",
        correct_en="The solenoid's North (N) pole",
        distractors_zh=["通电螺线管的 S 极", "电源正极所在方向", "电子实际定向移动方向"],
        distractors_en=[
            "The solenoid's South (S) pole",
            "The positive terminal of the battery",
            "The direction of electron drift",
        ],
        explanation_zh=solution_zh,
        explanation_en="With fingers curled along conventional current, the thumb points along the internal field to the North pole.",
        misc_codes=(
            "jp_ampere_right_hand_err",
            "domain_boundary_omitted",
            "jp_charge_attract_current_err",
        ),
        steps_zh=(
            "第1步，先画一小段弯曲的绕线。",
            "第2步，把沿导线的电流方向与螺线管的轴线区分开。",
            "第3步，依照安培定则区分四指和拇指分别对应的方向。" + solution_zh,
        ),
    )


def _jp_m8_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        solution_zh = "串联保证电流相等，A 匝数多故磁性更强；电流减小使两者磁性均减弱；仅凭铁芯相同不能断定磁性相同。"
        return kc_spec(
            stem_zh="设两电磁铁相距足够远，使用相同的未饱和软铁芯，忽略剩磁，绕线长度范围、线圈直径相同。在串联着电磁铁 A（100 匝）和电磁铁 B（50 匝）的探究电路中，将滑动变阻器滑片向右移动使总电流减小但仍为正值，下列判断正确的是：",
            stem_en="Two well-separated electromagnets with identical unsaturated soft iron cores (negligible remanence) and equal winding lengths and diameters, A (100 turns) and B (50 turns) are in series. A rheostat reduces the current without cutting it off. Which statement is correct?",
            correct_zh="A 的磁性仍比 B 强，且两者磁性都随电流减小而减弱",
            correct_en="A is still stronger than B, and both weaken as current drops",
            distractors_zh=[
                "串联时流过 B 的电流更大，故 B 磁性更强",
                "两者磁极保持不变，所以磁性强弱都不变",
                "铁芯相同，所以两者始终一样强",
            ],
            distractors_en=[
                "B carries more current so it is stronger",
                "Both retain their poles, so their strengths stay unchanged",
                "Identical cores make them equally strong throughout",
            ],
            explanation_zh=solution_zh,
            explanation_en="Series equalizes current (A stronger due to more turns); reducing current weakens both.",
            misc_codes=(
                "jp_series_current_attenuate",
                "jp_ampere_right_hand_err",
                "jp_ctrl_var_uncontrolled",
            ),
            steps_zh=(
                "第1步，沿串联电路比较两线圈的电流。",
                "第2步，在其他条件相同时，比一比相同长度内的匝数。",
                "第3步，先横向比较两线圈，再分别比较调节前后。" + solution_zh,
            ),
        )
    solution_zh = "在本题条件下，电流不变时增加匝数，或匝数不变时增大电流，都能增强磁性。只反转电流方向则磁极互换，强弱不变。"
    return kc_spec(
        stem_zh="在探究“影响电磁铁磁性强弱的因素”实验中，软铁芯不变且未饱和，忽略剩磁，线圈长和直径一定，每次只改变一个因素，能有效增强电磁铁磁性的措施是：",
        stem_en="To strengthen an electromagnet's magnetic field, keep its unsaturated soft iron core and winding dimensions fixed. Ignore remanence. Which single change works?",
        correct_zh="增大线圈中的电流或增加线圈匝数",
        correct_en="Increase the coil current or add more wire turns",
        distractors_zh=[
            "加长通电时间，电流和匝数不变",
            "保持电流不变，减少线圈匝数",
            "对调电源正负极改变电流方向",
        ],
        distractors_en=[
            "Leave it on longer at the same current and number of turns",
            "Reduce the number of turns at the same current",
            "Reverse the battery polarity only",
        ],
        explanation_zh=solution_zh,
        explanation_en="Field strength increases with current and turns; reversing polarity only flips N and S poles.",
        misc_codes=(
            "jp_ctrl_var_uncontrolled",
            "domain_boundary_omitted",
            "jp_ampere_right_hand_err",
        ),
        steps_zh=(
            "第1步，先画出线圈、铁芯和电源。",
            "第2步，逐项检查是否只改变了一个因素。",
            "第3步，区分磁极位置变化与磁性强弱变化。" + solution_zh,
        ),
    )


def _jp_m8_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        solution_zh = "换向器使线圈每转过平衡位置改变一次线圈中的电流方向，以维持转动。比较启动时同一位置的受力，只改电流或只改磁场方向时受力反转；同时改变两个方向则受力方向（转向）不变。"
        return kc_spec(
            stem_zh="在单线圈直流电动机模型中，比较线圈从同一非平衡位置静止启动的情况。关于两半环换向器的作用以及同时对调电源两极和磁极后的启动方向，哪项正确？",
            stem_en="Compare starts from rest at the same position with nonzero turning effect. In a single-coil DC motor with a split ring, what does the commutator do, and what happens if BOTH current and magnetic poles are reversed?",
            correct_zh="换向器使线圈每转过平衡位置自动改变电流方向；同时对调电源与磁极，转向不变",
            correct_en="Commutator reverses coil current every half-turn; reversing both current and field keeps rotation direction",
            distractors_zh=[
                "换向器把机械能变成电能，同时对调两者会反转",
                "换向器每半转改变一次电流方向，同时对调两者会反转",
                "换向器保持线圈电流方向不变，同时对调两者转向也不变",
            ],
            distractors_en=[
                "The commutator generates electricity, reversing both reverses the start",
                "Coil current reverses every half-turn, reversing both reverses the start",
                "Coil current stays unchanged, reversing both preserves the starting direction",
            ],
            explanation_zh=solution_zh,
            explanation_en="The split ring reverses coil current each half-turn to maintain rotation. Reversing either the field or the current reverses the magnetic force at startup. Reversing both preserves its direction.",
            misc_codes=(
                "jp_motor_vs_gen_principle",
                "jp_motor_commutator_force_err",
                "converse_confusion",
            ),
            steps_zh=(
                "第1步，在同一线圈位置比较受力方向。",
                "第2步，分别考虑只交换电源两极和只交换磁极的结果。",
                "第3步，将这两种改变叠加，再检查换向器在转动中起什么作用。" + solution_zh,
            ),
        )
    solution_zh = "电动机是“通电导体在磁场中受力运动”（电能→机械能）；发电机是“闭合电路部分导体切割磁感线”（机械能→电能）。"
    return kc_spec(
        stem_zh="在初中所学的直流电动机和发电机模型中，关于它们的工作原理及能量转化，下列说法正确的是：",
        stem_en="Which statement about a simple DC motor and generator is correct?",
        correct_zh="发电机利用电磁感应原理，把机械能转化为电能",
        correct_en="Generators use electromagnetic induction to convert mechanical energy to electrical energy",
        distractors_zh=[
            "电动机利用电磁感应原理，把机械能转化为电能",
            "发电机利用通电导体在磁场中受力，把电能转机械能",
            "在恒定磁场中，闭合回路仅一段导体沿磁感线平行运动也能产生感应电流",
        ],
        distractors_en=[
            "Motors use electromagnetic induction to generate electricity",
            "Generators convert electrical energy into mechanical rotation",
            "Moving just one section of a closed loop parallel to a steady field induces current",
        ],
        explanation_zh=solution_zh,
        explanation_en="In this model a motor uses magnetic forces on current-carrying wires to produce motion. The generator turns mechanical energy into electrical energy by induction.",
        misc_codes=(
            "jp_motor_vs_gen_principle",
            "domain_boundary_omitted",
            "jp_em_induction_parallel_cut",
        ),
        steps_zh=(
            "第1步，画出发电和驱动负载时各自的能量流向。",
            "第2步，辨别装置主要利用磁场对电流的作用还是电磁感应。",
            "第3步，再检查运动方向与磁感线的关系。" + solution_zh,
        ),
    )


def _jp_m8_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        case = rng.choice(
            [
                ("开关闭合，导体沿磁感线方向平行移动", "电流计无持续偏转，导体没有切割磁感线"),
                (
                    "导体斜向切割磁感线运动，但开关处于断开状态",
                    "电流计无持续偏转，没有形成闭合回路",
                ),
            ]
        )
        solution_zh = "本实验只有一段直导体运动。沿恒定磁场方向移动不切割磁感线。即使切割磁感线，开关断开时也没有持续电流。"
        return kc_spec(
            stem_zh=f"探究电磁感应实验中，电路无电源，只有一段导体在恒定磁场中运动，其余导线和灵敏电流计固定，出现“{case[0]}”，观察到的现象及依据是：",
            stem_en="In a steady field a single rod moves parallel to the field in a closed circuit with a galvanometer. What happens?"
            if "平行" in case[0]
            else "A rod cuts field lines at an angle in a steady field. The switch is open. What does the galvanometer show?",
            correct_zh=case[1],
            correct_en=(
                "No sustained deflection, as the rod does not cut field lines"
                if "平行" in case[0]
                else "No sustained deflection, as there is no closed path"
            ),
            distractors_zh=[
                "电流计指针持续偏转，因为只要导体运动就有感应电流",
                "装置将电能转化为机械能，导体会自行弹出磁场",
                "只需把磁体换成更强的磁铁，不闭合回路也会产生持续电流",
            ],
            distractors_en=[
                "Sustained deflection, since any motion induces current",
                "Electrical energy drives the rod out of the field",
                "A stronger magnet allows a sustained current even with the switch open",
            ],
            misc_codes=(
                "jp_em_induction_parallel_cut",
                "jp_motor_vs_gen_principle",
                "domain_boundary_omitted",
            ),
            explanation_zh=solution_zh,
            explanation_en="Motion parallel to the steady field gives no motional emf. An open switch prevents sustained current even when the rod cuts field lines.",
            steps_zh=(
                "核查电路开关是否闭合",
                "判断导体运动方向是否与磁感线相交（切割）",
                "联系电路状态和导体运动方式，判断电流计会不会持续偏转" + solution_zh,
            ),
        )
    motion = rng.choice(
        [
            (
                "在磁场中沿垂直于导体和磁场的方向运动",
                "moves perpendicular to both its length and the field lines",
                True,
            ),
            ("静止在磁场中", "is held stationary", False),
        ]
    )
    if motion[2]:
        correct_zh = "电流计指针偏转，机械能转化为电能"
        correct_en = "Galvanometer deflects; mechanical energy turns into electrical energy"
        d1 = "电流计指针不偏转，且实验装置中需要外接电源供电"
        d2 = "电流计指针偏转，电能转化为机械能"
        d3 = "导体只要顺着磁感线平行运动就能产生更大感应电流"
    else:
        correct_zh = "此时不偏转，回路中没有感应电流"
        correct_en = "No induced current, so the pointer stays at zero"
        d1 = "只要把静止导体放在磁场中就会一直产生感应电流"
        d2 = "电磁感应现象中主要把电能转化为机械能驱动物体"
        d3 = "断开开关时只要快速切割磁感线仍会有持续感应电流"
    solution_zh = "这里磁场恒定，只有直导体可动。它在闭合回路中沿同时垂直于自身和磁场的方向切割磁感线时，回路中就有感应电流。导体静止时没有这种变化。发电机利用电磁感应把机械能转化为电能。"
    return kc_spec(
        stem_zh=f"将灵敏电流计与导体 $ab$ 组成闭合回路并置于恒定的匀强磁场中（直导体垂直于磁场，只有它能移动，回路其余部分固定，无外接电源）。关于导体 $ab$ {motion[0]}时的电磁感应规律，下列说法正确的是：",
        stem_en=f"A conductor $ab$ connected only to a galvanometer {motion[1]} in a steady uniform field normal to the rod, with the rest of the loop fixed. Which statement holds?",
        correct_zh=correct_zh,
        correct_en=correct_en,
        distractors_zh=[d1, d2, d3],
        distractors_en=[
            "No deflection; battery needed"
            if motion[2]
            else "Even at rest it produces a continuous current",
            "The pointer deflects, with electrical energy converted to mechanical energy"
            if motion[2]
            else "Induction uses electrical energy to drive the rod",
            "Parallel motion induces stronger current"
            if motion[2]
            else "An open loop sustains current if the rod moves fast enough",
        ],
        misc_codes=(
            "domain_boundary_omitted",
            "jp_motor_vs_gen_principle",
            "jp_em_induction_parallel_cut",
        ),
        explanation_zh=solution_zh,
        explanation_en="In this steady field a rod moving perpendicular to both its length and the field cuts field lines and drives a current in the closed loop. A stationary rod does not. Generators use induction to turn mechanical energy into electrical energy.",
        steps_zh=(
            "检查装置中是否有外接电源",
            "判断电路是否闭合以及导体是否切割磁感线",
            "检查装置可能的能量来源与指针现象是否相符" + solution_zh,
        ),
    )


def _jp_m6_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        solution_zh = "同种电荷相互排斥（带电体也能吸引不带电的轻小物体）；橡胶棒带负电排斥小球故小球必带负电；负电荷（自由电子）移动方向与规定电流方向相反。"
        return kc_spec(
            stem_zh="用毛皮摩擦过的橡胶棒去靠近一个悬挂的轻质小球，发现两者相互排斥，请判断小球的电性，并说明金属导线中自由电子定向移动的方向与电流方向的关系：",
            stem_en="A fur-rubbed rubber rod repels a hanging pith ball. Identify the ball charge and how electron drift compares to current direction:",
            correct_zh="小球一定带负电；金属中自由电子定向移动方向与电流方向相反",
            correct_en="Ball is negatively charged; metal electron drift is opposite to conventional current",
            distractors_zh=[
                "小球可能不带电；自由电子定向移动方向与电流方向相反",
                "小球一定带正电；自由电子定向移动方向与电流方向相反",
                "小球一定带负电；自由电子定向移动方向与电流方向相同",
            ],
            distractors_en=[
                "Ball may be neutral, electron drift opposes current",
                "Ball is positive, electron drift opposes current",
                "Ball is negative, electron drift follows current",
            ],
            explanation_zh=solution_zh,
            explanation_en="Repulsion guarantees like charges (negative); conventional current is opposite to negative electron flow.",
            misc_codes=(
                "converse_confusion",
                "jp_charge_create_proton_move",
                "jp_charge_attract_current_err",
            ),
            steps_zh=(
                "第1步，先判断橡胶棒摩擦后带哪种电荷。",
                "第2步，比较带电体吸引和排斥轻小物体各能说明什么。",
                "第3步，再在导线上分别画出电子定向运动和电流的方向。" + solution_zh,
            ),
        )
    material = rng.choice(
        [
            (
                "丝绸摩擦过的玻璃棒",
                "glass rod rubbed with silk",
                "正电荷",
                "Positive charge",
                "玻璃棒失去电子带正电；毛皮摩擦过的橡胶棒得到电子带负电。",
                "Glass loses electrons (+); rubber rubbed with fur gains electrons (-).",
            ),
            (
                "毛皮摩擦过的橡胶棒",
                "rubber rod rubbed with fur",
                "负电荷",
                "Negative charge",
                "橡胶棒束缚电子能力强而得到电子带负电；摩擦起电本质是电子转移而非创造电荷。",
                "Rubber gains electrons (-) via electron transfer, not charge creation.",
            ),
        ]
    )
    solution_zh = rf"{material[4]} 物理学规定正电荷定向移动的方向为电流方向（金属导体中自由电子定向移动方向与电流方向相反）。"
    return kc_spec(
        stem_zh=rf"用{material[0]}带哪种电荷？电流方向又是怎样规定的？",
        stem_en=rf"A {material[1]} acquires what charge, and how is conventional current direction defined?",
        correct_zh=rf"{material[2]}；正电荷定向移动的方向",
        correct_en=rf"{material[3]}; direction of positive charge motion",
        distractors_zh=[
            rf"{material[2]}；自由电子定向移动的方向",
            rf"{'负电荷' if '正电荷' in material[2] else '正电荷'}；正电荷定向移动的方向",
            rf"{'负电荷' if '正电荷' in material[2] else '正电荷'}；负电荷定向移动的方向",
        ],
        distractors_en=[
            rf"{material[3]}; direction of electron motion",
            rf"{'Negative charge' if 'Positive' in material[3] else 'Positive charge'}; direction of positive charge motion",
            rf"{'Negative charge' if 'Positive' in material[3] else 'Positive charge'}; direction of negative charge motion",
        ],
        misc_codes=(
            "jp_charge_attract_current_err",
            "jp_charge_create_proton_move",
            "sign_inversion",
        ),
        explanation_zh=solution_zh,
        explanation_en=rf"{material[5]} Conventional current follows positive charge motion (opposite to electron drift in metals).",
        steps_zh=(
            r"第1步（判断摩擦起电本质）：回想摩擦这两种材料时的电子转移，判断棒得到还是失去电子。",
            "第2步，想一想规定电流方向时用的是哪种电荷的定向移动方向。",
            "第3步，金属中实际移动的带电粒子带哪种电荷？用它来核对两个方向的关系。" + solution_zh,
        ),
    )


def _jp_m6_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    u_total = rng.choice([6, 9, 12])
    u1 = rng.choice([2, 4])
    u2 = u_total - u1
    if unseen:
        # Parallel bulbs: same voltage U_total, currents add!
        i1 = rng.choice([0.2, 0.3])
        i2 = rng.choice([0.4, 0.5])
        i_tot = round(i1 + i2, 1)
        solution_zh = rf"并联电路各支路电压相等均等于电源电压 ${u_total}\text{{ V}}$，干路总电流等于各支路电流之和 ${i1} + {i2} = {i_tot}\text{{ A}}$。"
        return kc_spec(
            stem_zh=rf"两盏不同规格小灯泡 $L_1, L_2$ 并联在电压为 ${u_total}\text{{ V}}$ 的电源上，流过 $L_1$、$L_2$ 支路的电流分别为 ${i1}\text{{ A}}$ 和 ${i2}\text{{ A}}$，则 $L_2$ 两端电压与干路总电流分别是：",
            stem_en=rf"Two distinct bulbs $L_1, L_2$ are in parallel across ${u_total}\text{{ V}}$ with branch currents ${i1}\text{{ A}}$ and ${i2}\text{{ A}}$. Find $U_2$ and total current:",
            correct_zh=rf"$U_2 = {u_total}\text{{ V}},\; I_\text{{总}} = {i_tot}\text{{ A}}$",
            correct_en=rf"$U_2 = {u_total}\text{{ V}},\; I_\text{{tot}} = {i_tot}\text{{ A}}$",
            distractors_zh=[
                rf"$U_2 = {u_total / 2:g}\text{{ V}},\; I_\text{{总}} = {i_tot}\text{{ A}}$",
                rf"$U_2 = {u_total}\text{{ V}},\; I_\text{{总}} = {i2}\text{{ A}}$",
                rf"$U_2 = {u_total}\text{{ V}},\; I_\text{{总}} = {round(abs(i2 - i1), 1)}\text{{ A}}$",
            ],
            distractors_en=[
                rf"$U_2 = {u_total / 2:g}\text{{ V}},\; I_\text{{tot}} = {i_tot}\text{{ A}}$",
                rf"$U_2 = {u_total}\text{{ V}},\; I_\text{{tot}} = {i2}\text{{ A}}$",
                rf"$U_2 = {u_total}\text{{ V}},\; I_\text{{tot}} = {round(abs(i2 - i1), 1)}\text{{ A}}$",
            ],
            misc_codes=("jp_series_parallel_id_err", "jp_ohm_local_mismatch", "sign_inversion"),
            explanation_zh=solution_zh,
            explanation_en=rf"In parallel, branch voltages equal ${u_total}$ V and total current equals ${i1} + {i2} = {i_tot}$ A.",
            steps_zh=(
                "第1步，分别找出两盏灯的两个接线点。",
                "第2步，比较第二盏灯与电源接在哪两个节点上。",
                "第3步，在分流处标出电流方向，检查流入与流出的电流。" + solution_zh,
            ),
        )
    solution_zh = rf"串联电路电流处处相等（$I_1 = I_2$），总电压等于各用电器两端电压之和（$U = U_1 + U_2$），故 $U_2 = {u_total} - {u1} = {u2}\text{{ V}}$。"
    return kc_spec(
        stem_zh=rf"在由两盏不同规格小灯泡 $L_1, L_2$ 组成的串联电路中，测得电源总电压 $U = {u_total}\text{{ V}}$，灯 $L_1$ 两端电压 $U_1 = {u1}\text{{ V}}$，若流过 $L_1$ 的电流为 $I_1$，则灯 $L_2$ 两端电压 $U_2$ 与电流 $I_2$ 满足：",
        stem_en=rf"In a series circuit of two distinct bulbs $L_1, L_2$ across $U = {u_total}\text{{ V}}$, $U_1 = {u1}\text{{ V}}$. Let $I_1$ be the current through $L_1$. Find $U_2$ and compare $I_2$ with $I_1$:",
        correct_zh=rf"$U_2 = {u2}\text{{ V}},\; I_2 = I_1$",
        correct_en=rf"$U_2 = {u2}\text{{ V}},\; I_2 = I_1$",
        distractors_zh=[
            rf"$U_2 = {u1}\text{{ V}},\; I_2 = I_1$",
            rf"$U_2 = {u_total}\text{{ V}},\; I_2 = I_1$",
            rf"$U_2 = {u2}\text{{ V}},\; I_2 < I_1$",
        ],
        distractors_en=[
            rf"$U_2 = {u1}\text{{ V}},\; I_2 = I_1$",
            rf"$U_2 = {u_total}\text{{ V}},\; I_2 = I_1$",
            rf"$U_2 = {u2}\text{{ V}},\; I_2 < I_1$",
        ],
        misc_codes=(
            "domain_boundary_omitted",
            "jp_series_parallel_id_err",
            "jp_series_current_attenuate",
        ),
        explanation_zh=solution_zh,
        explanation_en=rf"In series, current is identical ($I_2 = I_1$) and voltages add ($U_2 = {u_total} - {u1} = {u2}\text{{ V}}$).",
        steps_zh=(
            r"第1步（判别连接方式）：两灯首尾依次相连，只有一条电流路径，为串联电路。",
            "第2步，沿唯一通路追踪电流，检查中途是否有分流点。",
            "第3步，把两灯的电压放在一起，看能否与电源电压对应。" + solution_zh,
        ),
    )


TEMPLATES: dict[str, KcSpecFn] = {
    "j_phys.m1.k1": _jp_m1_k1,
    "j_phys.m1.k2": _jp_m1_k2,
    "j_phys.m1.k3": _jp_m1_k3,
    "j_phys.m1.k4": _jp_m1_k4,
    "j_phys.m1.k5": _jp_m1_k5,
    "j_phys.m1.k6": _jp_m1_k6,
    "j_phys.m2.k1": _jp_m2_k1,
    "j_phys.m2.k2": _jp_m2_k2,
    "j_phys.m2.k3": _jp_m2_k3,
    "j_phys.m2.k4": _jp_m2_k4,
    "j_phys.m2.k5": _jp_m2_k5,
    "j_phys.m2.k6": _jp_m2_k6,
    "j_phys.m3.k2": _jp_m3_k2,
    "j_phys.m3.k4": _jp_m3_k4,
    "j_phys.m3.k5": _jp_m3_k5,
    "j_phys.m3.k6": _jp_m3_k6,
    "j_phys.m3.k7": _jp_m3_k7,
    "j_phys.m4.k1": _jp_m4_k1,
    "j_phys.m4.k3": _jp_m4_k3,
    "j_phys.m4.k4": _jp_m4_k4,
    "j_phys.m4.k5": _jp_m4_k5,
    "j_phys.m4.k6": _jp_m4_k6,
    "j_phys.m5.k2": _jp_m5_k2,
    "j_phys.m5.k3": _jp_m5_k3,
    "j_phys.m5.k4": _jp_m5_k4,
    "j_phys.m5.k5": _jp_m5_k5,
    "j_phys.m5.k6": _jp_m5_k6,
    "j_phys.m6.k1": _jp_m6_k1,
    "j_phys.m6.k2": _jp_m6_k2,
    "j_phys.m6.k3": _jp_m6_k3,
    "j_phys.m6.k4": _jp_m6_k4,
    "j_phys.m6.k5": _jp_m6_k5,
    "j_phys.m6.k6": _jp_m6_k6,
    "j_phys.m7.k1": _jp_m7_k1,
    "j_phys.m7.k3": _jp_m7_k3,
    "j_phys.m7.k4": _jp_m7_k4,
    "j_phys.m7.k5": _jp_m7_k5,
    "j_phys.m7.k6": _jp_m7_k6,
    "j_phys.m8.k2": _jp_m8_k2,
    "j_phys.m8.k3": _jp_m8_k3,
    "j_phys.m8.k4": _jp_m8_k4,
    "j_phys.m8.k5": _jp_m8_k5,
}


# ---------------------------------------------------------------------------
# v2 Junior Physics Anchor & Flagship Sub-KCs (45 unique Sub-KCs)
# ---------------------------------------------------------------------------


def _jp_u01_t01_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    start_cm = rng.choice([2, 3])
    end_mm = rng.choice([54.0, 66.0])
    # ruler div = 1 mm = 0.1 cm -> record to 0.01 cm, e.g. 3.44 cm
    end_cm = end_mm / 10.0 + 0.04
    ans_cm = round(end_cm - start_cm, 2)
    if unseen:
        # Remove the estimated digit without rounding it into the preceding place.
        val_rec = rng.choice([18.42, 23.75, 31.08])
        scale_reading = round(val_rec * 100) // 10 / 10
        return kc_spec(
            stem_zh=f"某同学用刻度尺测得物理课本宽度记录为 ${val_rec:.2f}\\text{{ cm}}$（操作与读数完全规范，已估读到分度值的下一位）。由此可反推该刻度尺的分度值及直接读出的部分分别是：",
            stem_en=f"A properly recorded textbook width is ${val_rec:.2f}\\text{{ cm}}$ (estimated to one digit past the smallest division). Find the ruler's division and reading before the estimated digit:",
            correct_zh=f"分度值 $1\\text{{ mm}}$，直接读出 ${scale_reading:.1f}\\text{{ cm}}$",
            correct_en=f"Division $1\\text{{ mm}}$, scale reading ${scale_reading:.1f}\\text{{ cm}}$",
            distractors_zh=[
                f"分度值 $1\\text{{ cm}}$，直接读出 ${int(val_rec)}\\text{{ cm}}$",
                f"分度值 $0.1\\text{{ mm}}$，直接读出 ${val_rec:.2f}\\text{{ cm}}$",
                f"分度值 $1\\text{{ mm}}$，直接读出 ${scale_reading + 0.1:.1f}\\text{{ cm}}$",
            ],
            distractors_en=[
                f"Division $1\\text{{ cm}}$, scale reading ${int(val_rec)}\\text{{ cm}}$",
                f"Division $0.1\\text{{ mm}}$, scale reading ${val_rec:.2f}\\text{{ cm}}$",
                f"Division $1\\text{{ mm}}$, scale reading ${scale_reading + 0.1:.1f}\\text{{ cm}}$",
            ],
            misc_codes=(
                "jp_si_area_vol_unit_err",
                "jp_reading_parallax_div_err",
                "formula_misapplied",
            ),
            explanation_zh=f"倒数第二位数字所在数位即分度值所在位：${val_rec:.2f}\\text{{ cm}}$ 中十分位为分度值（$0.1\\text{{ cm}} = 1\\text{{ mm}}$），去掉末位后，${scale_reading:.1f}\\text{{ cm}}$ 是直接读出的部分，末位为估读值。",
            explanation_en=f"The second-to-last digit is the division place ($0.1\\text{{ cm}} = 1\\text{{ mm}}$); ${scale_reading:.1f}\\text{{ cm}}$ is read from the scale.",
            steps_zh=(
                "记录以厘米为单位。先找出最后一位数字所在的数位。",
                "规范读数中只有末位是估读位。保留分度值对应的那一位时，不把估读位四舍五入进去。",
                f"分度值是 $0.1\\text{{ cm}}=1\\text{{ mm}}$，直接读出的部分为 ${scale_reading:.1f}\\text{{ cm}}$。",
            ),
        )
    return kc_spec(
        stem_zh=f"用分度值为 $1\\text{{ mm}}$ 的刻度尺测木块长度：木块左端对齐 ${start_cm}.00\\text{{ cm}}$ 刻度线，右端估读为 ${end_cm:.2f}\\text{{ cm}}$（视线垂直尺面并估读到分度值下一位）。木块长度的正确记录是：",
        stem_en=f"A ruler with $1\\text{{ mm}}$ divisions aligns a block from ${start_cm}.00\\text{{ cm}}$ to an estimated ${end_cm:.2f}\\text{{ cm}}$. Record its length:",
        correct_zh=f"${ans_cm:.2f}\\text{{ cm}}$",
        correct_en=f"${ans_cm:.2f}\\text{{ cm}}$",
        distractors_zh=[
            f"${end_cm:.2f}\\text{{ cm}}$",
            f"${ans_cm:.1f}\\text{{ cm}}$",
            f"${ans_cm * 10:.2f}\\text{{ cm}}$",
        ],
        distractors_en=[
            f"${end_cm:.2f}\\text{{ cm}}$",
            f"${ans_cm:.1f}\\text{{ cm}}$",
            f"${ans_cm * 10:.2f}\\text{{ cm}}$",
        ],
        misc_codes=(
            "jp_ruler_zero_offset_miss",
            "jp_reading_parallax_div_err",
            "jp_si_area_vol_unit_err",
        ),
        explanation_zh=f"未从零刻度开始需作差：${end_cm:.2f} - {start_cm}.00 = {ans_cm:.2f}\\text{{ cm}}$；分度值 $1\\text{{ mm}} = 0.1\\text{{ cm}}$，必须估读到分度值下一位（$0.01\\text{{ cm}}$）。",
        explanation_en=f"Subtract the non-zero start ({end_cm:.2f} - {start_cm}.00 = {ans_cm:.2f} cm) and include one estimated digit (0.01 cm).",
        steps_zh=(
            f"先减起始刻度 ${start_cm}.00\\text{{ cm}}$",
            "识别分度值 $1\\text{ mm} = 0.1\\text{ cm}$",
            f"估读到下一位记作 ${ans_cm:.2f}\\text{{ cm}}$",
        ),
    )


def _jp_u01_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    v_ms = rng.choice([5, 10, 15, 20])
    v_kmh = v_ms * 3.6
    t_h = rng.choice([2, 3])
    s_km = v_kmh * t_h
    if unseen:
        # Reverse conversion: given distance in km and time in min, find speed in m/s!
        t_min = rng.choice([20, 30])
        s_rev = v_kmh * t_min / 60
        return kc_spec(
            stem_zh=f"某城际列车匀速行驶 ${s_rev:g}\\text{{ km}}$ 用时 ${t_min}\\text{{ min}}$，将其平均速度换算为国际单位 $\\text{{m/s}}$ 应为：",
            stem_en=f"An intercity train covers ${s_rev:g}\\text{{ km}}$ in ${t_min}\\text{{ min}}$. Find its speed in $\\text{{m/s}}$:",
            correct_zh=f"${v_ms}\\text{{ m/s}}$",
            correct_en=f"${v_ms}\\text{{ m/s}}$",
            distractors_zh=[
                f"${v_kmh:g}\\text{{ m/s}}$",
                f"${round(v_kmh * 3.6, 1):g}\\text{{ m/s}}$",
                f"${round(s_rev / t_min, 2):g}\\text{{ m/s}}$",
            ],
            distractors_en=[
                f"${v_kmh:g}\\text{{ m/s}}$",
                f"${round(v_kmh * 3.6, 1):g}\\text{{ m/s}}$",
                f"${round(s_rev / t_min, 2):g}\\text{{ m/s}}$",
            ],
            misc_codes=(
                "jp_speed_unit_unconverted",
                "formula_misapplied",
                "jp_si_area_vol_unit_err",
            ),
            explanation_zh=f"先算时速 $v = \\frac{{{s_rev:g}\\text{{ km}}}}{{{t_min}/60\\text{{ h}}}} = {v_kmh:g}\\text{{ km/h}}$，再除以 $3.6$ 换算为 ${v_ms}\\text{{ m/s}}$。",
            explanation_en=f"Speed is ${s_rev:g}/({t_min}/60) = {v_kmh:g}$ km/h $= {v_ms}$ m/s.",
            steps_zh=(
                f"先将 ${t_min}\\text{{ min}}$ 换算为小时求时速",
                f"得到 ${v_kmh:g}\\text{{ km/h}}$",
                f"除以 $3.6$ 换算为 ${v_ms}\\text{{ m/s}}$",
            ),
        )
    return kc_spec(
        stem_zh=f"某列车在平直线路上以恒定速度行驶，速度为 ${v_ms}\\text{{ m/s}}$，按此速度行驶 ${t_h}\\text{{ h}}$，则其换算后的时速与通过的路程分别是：",
        stem_en=f"A train moves at ${v_ms}\\text{{ m/s}}$ for ${t_h}\\text{{ h}}$. Find its speed in $\\text{{km/h}}$ and distance traveled:",
        correct_zh=f"${v_kmh:g}\\text{{ km/h}}$，路程 ${s_km:g}\\text{{ km}}$",
        correct_en=f"${v_kmh:g}\\text{{ km/h}}$, distance ${s_km:g}\\text{{ km}}$",
        distractors_zh=[
            f"${v_ms / 3.6:.2f}\\text{{ km/h}}$，路程 ${v_ms * t_h / 3.6:.2f}\\text{{ km}}$",
            f"${v_ms * 3.6:g}\\text{{ km/h}}$，路程 ${v_kmh / t_h:g}\\text{{ km}}$",
            f"${v_ms * 10}\\text{{ km/h}}$，路程 ${v_ms * 10 * t_h}\\text{{ km}}$",
        ],
        distractors_en=[
            f"${v_ms / 3.6:.2f}\\text{{ km/h}}$, ${v_ms * t_h / 3.6:.2f}\\text{{ km}}$",
            f"${v_kmh:g}\\text{{ km/h}}$, ${v_kmh / t_h:g}\\text{{ km}}$",
            f"${v_ms * 10}\\text{{ km/h}}$, ${v_ms * 10 * t_h}\\text{{ km}}$",
        ],
        misc_codes=("jp_speed_unit_unconverted", "formula_misapplied", "jp_si_area_vol_unit_err"),
        explanation_zh=f"$1\\text{{ m/s}} = 3.6\\text{{ km/h}}$，故 ${v_ms}\\text{{ m/s}} = {v_kmh:g}\\text{{ km/h}}$；行驶 ${t_h}\\text{{ h}}$ 路程 $s = vt = {v_kmh:g}\\times{t_h} = {s_km:g}\\text{{ km}}$。",
        explanation_en=f"Multiply m/s by 3.6 to get {v_kmh:g} km/h, then $s = vt = {s_km:g}$ km.",
        steps_zh=(
            "分别把一米和一秒换成千米和小时，写出速度单位之间的进率。",
            "先统一速度和时间的单位，再用 $s=vt$ 求这段路程。",
            f"${v_kmh:g}\\text{{ km/h}}$，路程 ${s_km:g}\\text{{ km}}$",
        ),
    )


def _jp_u01_t05_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    v1, v2 = rng.choice([(4, 12), (3, 6), (10, 15)])
    harm = Fraction(2 * v1 * v2, v1 + v2)
    arith = Fraction(v1 + v2, 2)
    if unseen:
        # Equal TIME halves vs harmonic mean contrast + return trip!
        return kc_spec(
            stem_zh=f"小车沿平直轨道单向行驶，前一半时间内平均速度为 ${v1}\\text{{ m/s}}$，后一半时间内平均速度为 ${v2}\\text{{ m/s}}$（两段耗时相等），则全程的平均速度为：",
            stem_en=f"A cart travels in one direction on a straight track at ${v1}\\text{{ m/s}}$ for the first half of time and ${v2}\\text{{ m/s}}$ for the second half of time. Average speed:",
            correct_zh=f"${fmt_frac(arith)}\\text{{ m/s}}$",
            correct_en=f"${fmt_frac(arith)}\\text{{ m/s}}$",
            distractors_zh=[
                f"${fmt_frac(harm)}\\text{{ m/s}}$",
                f"${v1 + v2}\\text{{ m/s}}$",
                f"${fmt_frac(Fraction(v1 + 2 * v2, 3))}\\text{{ m/s}}$",
            ],
            distractors_en=[
                f"${fmt_frac(harm)}\\text{{ m/s}}$",
                f"${v1 + v2}\\text{{ m/s}}$",
                f"${fmt_frac(Fraction(v1 + 2 * v2, 3))}\\text{{ m/s}}$",
            ],
            misc_codes=("jp_avg_speed_arith_mean", "formula_misapplied", "domain_boundary_omitted"),
            explanation_zh=f"设两段耗时各为 $t$，总路程 $s = {v1}t + {v2}t$，总时间 $2t$，故平均速度 $v = \\frac{{{v1}+{v2}}}{{2}} = {fmt_frac(arith)}\\text{{ m/s}}$。这里两段各用相同的时间。",
            explanation_en=f"Equal time halves $t$ give $\\bar{{v}} = ({v1}t+{v2}t)/(2t) = {fmt_frac(arith)}$ m/s.",
            steps_zh=(
                "注意题干是“前一半时间”而非“前一半路程”",
                f"设总时间 $2t$，算出总路程 $({v1}+{v2})t$",
                f"平均速度为 ${fmt_frac(arith)}\\text{{ m/s}}$",
            ),
        )
    return kc_spec(
        stem_zh=f"一物体沿直线单向运动，前半程速度为 ${v1}\\text{{ m/s}}$，后半程速度为 ${v2}\\text{{ m/s}}$（两段路程相等），则全程的平均速度是：",
        stem_en=f"An object travels the first half of distance at ${v1}\\text{{ m/s}}$ and the second half at ${v2}\\text{{ m/s}}$. Find average speed:",
        correct_zh=f"${fmt_frac(harm)}\\text{{ m/s}}$",
        correct_en=f"${fmt_frac(harm)}\\text{{ m/s}}$",
        distractors_zh=[
            f"${fmt_frac(arith)}\\text{{ m/s}}$",
            f"${v1 + v2}\\text{{ m/s}}$",
            f"${fmt_frac(harm * 100)}\\text{{ m/s}}$",
        ],
        distractors_en=[
            f"${fmt_frac(arith)}\\text{{ m/s}}$",
            f"${v1 + v2}\\text{{ m/s}}$",
            f"${fmt_frac(harm * 100)}\\text{{ m/s}}$",
        ],
        misc_codes=("jp_avg_speed_arith_mean", "formula_misapplied", "jp_si_area_vol_unit_err"),
        explanation_zh=f"平均速度必须用总路程除以总时间。设总路程 $2s$，总时间 $t = \\frac{{s}}{{{v1}}} + \\frac{{s}}{{{v2}}}$，故 $v = \\frac{{2v_1v_2}}{{v_1+v_2}} = {fmt_frac(harm)}\\text{{ m/s}}$，不能直接算算术平均数 ${fmt_frac(arith)}$。",
        explanation_en=f"Total distance / total time gives harmonic mean $2v_1v_2/(v_1+v_2) = {fmt_frac(harm)}$ m/s.",
        steps_zh=(
            "设前半程与后半程各为 $s$，总路程 $2s$",
            f"分别表示两段时间 $s/{v1}$ 与 $s/{v2}$",
            f"求总路程/总时间得 ${fmt_frac(harm)}\\text{{ m/s}}$",
        ),
    )


def _jp_u02_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        inst = rng.choice(
            ["逐渐往保温瓶里倒水时空气柱越来越短", "同一根弦在张力不变时有效弦长缩短"]
        )
        return kc_spec(
            stem_zh=f"在声学探究活动中观察“{inst}”，听到的声音越来越“尖细”，这一现象中发生变化的主要声音特征是：",
            stem_en="As the air column in a bottle gets shorter while filling, its tone gets sharper. Which property changes?"
            if "空气" in inst
            else "Shorten a vibrating string at fixed tension. Which property describes the sharper sound?",
            correct_zh="音调变高",
            correct_en="Pitch increases",
            distractors_zh=[
                "响度变大",
                "只凭音调变化就能断定发声体的材料改变了",
                "声速变快",
            ],
            distractors_en=[
                "Loudness increases",
                "The pitch change alone proves the material changed",
                "Sound speed increases",
            ],
            misc_codes=(
                "jp_sound_pitch_loud_mix",
                "jp_ctrl_var_uncontrolled",
                "jp_sound_vacuum_propagate",
            ),
            explanation_zh="在这里，弦的有效振动部分或空气柱变短，频率增大，音调升高；声音的“尖细/低沉”对应音调，“大小/强弱”对应响度。",
            explanation_en="Shorter vibrating lengths vibrate faster (higher frequency), raising pitch.",
            steps_zh=(
                "先看发声部分的长度怎样变化，哪些条件保持不变。",
                "比较同样长的一段时间内振动的次数。音调和响度分别由什么因素影响？",
                "在这里，弦的有效振动部分或空气柱变短，频率增大，音调升高；声音的“尖细/低沉”对应音调，“大小/强弱”对应响度。",
            ),
        )
    mode = rng.choice(
        ["拨动同一伸出长度的钢尺，改变拨动幅度", "保持初始振幅大致相同，改变钢尺伸出桌沿的长度"]
    )
    is_amp = "改变拨动幅度" in mode
    ans = "探究响度与振幅的关系" if is_amp else "探究音调与频率的关系"
    wrong = "探究音调与频率的关系" if is_amp else "探究响度与振幅的关系"
    return kc_spec(
        stem_zh=f"把钢尺紧按在桌面上进行声现象控制变量实验。若实验操作为“{mode}”，则该步骤探究的是：",
        stem_en="At fixed overhang, vary the initial vibration amplitude of a steel ruler. What is being tested?"
        if is_amp
        else "Vary the overhang of a vibrating steel ruler at about the same initial amplitude. What is being tested?",
        correct_zh=ans,
        correct_en="Loudness vs amplitude" if is_amp else "Pitch vs frequency",
        distractors_zh=[
            wrong,
            "探究音色与钢尺材料种类的关系",
            "探究声音能否在真空环境中继续传播",
        ],
        distractors_en=[
            "Pitch vs frequency" if is_amp else "Loudness vs amplitude",
            "Timbre vs material",
            "Propagation in vacuum",
        ],
        misc_codes=(
            "jp_sound_pitch_loud_mix",
            "jp_ctrl_var_uncontrolled",
            "jp_sound_vacuum_propagate",
        ),
        explanation_zh="小幅振动时，固定伸出长度，改变振幅主要影响响度。保持初始振幅接近，增加伸出长度，振动变慢，音调降低。",
        explanation_en="At fixed length, changing amplitude affects loudness. Changing the overhang changes vibration frequency and pitch.",
        steps_zh=(
            "找出保持不变的物理量与主动改变的自变量",
            "区分振幅→响度、频率→音调",
            f"确定结论：{ans}",
        ),
    )


def _jp_u02_t05_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    t_echo = rng.choice([2, 3, 4])
    dist = 340 * t_echo // 2
    if unseen:
        # Sonar depth measurement in seawater (v = 1500 m/s) or echo time given distance!
        depth_m = rng.choice([750, 1500, 2250])
        t_sonar = round(2 * depth_m / 1500, 1)
        return kc_spec(
            stem_zh=f"静止科考船用同一探头垂直收发超声波测海深，忽略探头入水深度（海水中声速取 $1500\\text{{ m/s}}$），若该处海底实际深度为 ${depth_m}\\text{{ m}}$，则发射后经过多长时间收到海底回波？",
            stem_en=f"A stationary ship sends and receives vertical pulses at the water surface ($v=1500\\text{{ m/s}}$) at a site of depth ${depth_m}\\text{{ m}}$. How long until the echo returns?",
            correct_zh=f"${t_sonar:g}\\text{{ s}}$",
            correct_en=f"${t_sonar:g}\\text{{ s}}$",
            distractors_zh=[
                f"${round(depth_m / 1500, 2):g}\\text{{ s}}$",
                f"${round(2 * depth_m / 340, 1):g}\\text{{ s}}$",
                f"${round(2 * depth_m / 1500 * 1000, 1):g}\\text{{ s}}$",
            ],
            distractors_en=[
                f"${round(depth_m / 1500, 2):g}\\text{{ s}}$",
                f"${round(2 * depth_m / 340, 1):g}\\text{{ s}}$",
                f"${round(2 * depth_m / 1500 * 1000, 1):g}\\text{{ s}}$",
            ],
            misc_codes=(
                "jp_echo_roundtrip_half_miss",
                "jp_sound_vacuum_propagate",
                "jp_si_area_vol_unit_err",
            ),
            explanation_zh=f"超声波往返总路程 $s_\\text{{总}} = 2h = {2 * depth_m}\\text{{ m}}$，水中声速 $1500\\text{{ m/s}}$，故时间 $t = \\frac{{2h}}{{v}} = \\frac{{{2 * depth_m}}}{{1500}} = {t_sonar:g}\\text{{ s}}$。",
            explanation_en=f"Round-trip distance $2h = {2 * depth_m}$ m at $1500$ m/s takes $t = {t_sonar:g}$ s.",
            steps_zh=(
                "超声波走过往返两倍海深 $2h$",
                "选用海水中声速 $1500\\text{ m/s}$ 而非空气声速",
                f"计算 $t = 2h/v = {t_sonar:g}\\text{{ s}}$",
            ),
        )
    return kc_spec(
        stem_zh=f"静止在山谷中的同学大喊一声，经过 ${t_echo}\\text{{ s}}$ 后听到对面山崖传来的回声（已知声速为 $340\\text{{ m/s}}$）。将发声和接收视为同一点，采用教材中分辨回声的近似时间条件，选出距离和时间条件都正确的一项。",
        stem_en=f"A stationary hiker hears an echo after ${t_echo}\\text{{ s}}$ ($v=340\\text{{ m/s}}$). Treat the source and listener as one point. Choose the distance and the approximate classroom threshold for a distinct echo.",
        correct_zh=f"距离 ${dist}\\text{{ m}}$；人耳区分回声需 $\\Delta t \\ge 0.1\\text{{ s}}$",
        correct_en=f"${dist}\\text{{ m}}$; $\\Delta t \\ge 0.1\\text{{ s}}$",
        distractors_zh=[
            f"距离 ${dist * 2}\\text{{ m}}$；人耳区分回声需 $\\Delta t \\ge 0.1\\text{{ s}}$",
            f"距离 ${dist}\\text{{ m}}$；只要前方存在障碍物任意距离都能区分回声",
            f"距离 ${round(340 / t_echo, 1)}\\text{{ m}}$；人耳区分回声需 $\\Delta t \\ge 1.0\\text{{ s}}$",
        ],
        distractors_en=[
            f"${dist * 2}\\text{{ m}}$, $\\Delta t \\ge 0.1\\text{{ s}}$",
            f"${dist}\\text{{ m}}$, any positive delay",
            f"${round(340 / t_echo, 1)}\\text{{ m}}$, $\\Delta t \\ge 1.0\\text{{ s}}$",
        ],
        misc_codes=("jp_echo_roundtrip_half_miss", "domain_boundary_omitted", "formula_misapplied"),
        explanation_zh=f"声音往返走过 $2s = vt$，所以单程距离 $s = \\frac{{1}}{{2}}vt = \\frac{{1}}{{2}}\\times 340\\times {t_echo} = {dist}\\text{{ m}}$；这里采用的回声分辨时间约为 $0.1\\text{{ s}}$（$17\\text{{ m}}$）。",
        explanation_en=f"Echo travels round-trip $2s$, so $s = \\frac{{1}}{{2}}(340)({t_echo}) = {dist}$ m; the model uses $\\Delta t \\ge 0.1$ s.",
        steps_zh=(
            "把发声处、山崖和接收处标在同一张草图上。",
            "将声音的路程与单程距离比较，再检查回声返回的时间间隔是否足够。",
            f"单程距离为 $340\\times {t_echo}/2={dist}\\text{{ m}}$。按题设近似条件，反射声足够强时，延迟至少 $0.1\\text{{ s}}$ 可与原声分开。",
        ),
    )


def _jp_u03_t01_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    # thermometer reading below zero: -14 C vs -16 C vs -24 C
    val = rng.choice([-14, -16, -24])
    wrong_from_below = -(20 + (20 - abs(val))) if abs(val) < 20 else -(30 + (30 - abs(val)))
    upper = -(abs(val) // 10) * 10
    lower = upper - 10
    if unseen:
        # Uncalibrated thermometer / temperature difference from below zero to above zero!
        t_low = rng.choice([-8, -12, -15])
        t_high = rng.choice([6, 10, 14])
        dt_val = t_high - t_low
        return kc_spec(
            stem_zh=f"某地区早晨气温用温度计测得为 ${t_low}^\\circ\\text{{C}}$（液柱在 $0^\\circ\\text{{C}}$ 以下），中午气温回升到 ${t_high}^\\circ\\text{{C}}$，则中午比早晨温度升高了：",
            stem_en=f"Morning temperature is ${t_low}^\\circ\\text{{C}}$ and noon is ${t_high}^\\circ\\text{{C}}$. Find the temperature rise:",
            correct_zh=f"${dt_val}^\\circ\\text{{C}}$",
            correct_en=f"${dt_val}^\\circ\\text{{C}}$",
            distractors_zh=[
                f"${t_high + t_low}^\\circ\\text{{C}}$",
                f"${t_high}^\\circ\\text{{C}}$",
                f"$-{dt_val}^\\circ\\text{{C}}$",
            ],
            distractors_en=[
                f"${t_high + t_low}^\\circ\\text{{C}}$",
                f"${t_high}^\\circ\\text{{C}}$",
                f"$-{dt_val}^\\circ\\text{{C}}$",
            ],
            misc_codes=(
                "jp_thermo_below_zero_read",
                "jp_ruler_zero_offset_miss",
                "formula_misapplied",
            ),
            explanation_zh=f"温度升高量 $\\Delta t = t_\\text{{末}} - t_\\text{{初}} = {t_high} - ({t_low}) = {dt_val}^\\circ\\text{{C}}$（跨越零刻度线两段相加）。",
            explanation_en=f"Temperature rise $\\Delta t = {t_high} - ({t_low}) = {dt_val}^\\circ\\text{{C}}$.",
            steps_zh=(
                f"零下 ${abs(t_low)}^\\circ\\text{{C}}$ 记为 ${t_low}^\\circ\\text{{C}}$",
                f"计算温差 ${t_high} - ({t_low})$",
                f"得升温 ${dt_val}^\\circ\\text{{C}}$",
            ),
        )
    return kc_spec(
        stem_zh=f"某寒区实验室温度计分度值为 $1^\\circ\\text{{C}}$，观测时液柱上表面恰好在 $0^\\circ\\text{{C}}$ 刻度线下方（零下方向）第 ${abs(val)}$ 小格处（上面是 ${upper}^\\circ\\text{{C}}$、再下方是 ${lower}^\\circ\\text{{C}}$）。正确读数是：",
        stem_en=f"A thermometer ($1^\\circ\\text{{C}}$ div) has its meniscus ${abs(val)}$ divisions below $0^\\circ\\text{{C}}$ (between ${upper}^\\circ\\text{{C}}$ and ${lower}^\\circ\\text{{C}}$). Read the temperature:",
        correct_zh=f"${val}^\\circ\\text{{C}}$",
        correct_en=f"${val}^\\circ\\text{{C}}$",
        distractors_zh=[
            f"${abs(val)}^\\circ\\text{{C}}$",
            f"${wrong_from_below}^\\circ\\text{{C}}$",
            f"$-{abs(val) + 1}^\\circ\\text{{C}}$",
        ],
        distractors_en=[
            f"${abs(val)}^\\circ\\text{{C}}$",
            f"${wrong_from_below}^\\circ\\text{{C}}$",
            f"$-{abs(val) + 1}^\\circ\\text{{C}}$",
        ],
        misc_codes=(
            "jp_thermo_below_zero_read",
            "jp_ruler_zero_offset_miss",
            "jp_reading_parallax_div_err",
        ),
        explanation_zh=f"每向下数一小格，示数就减小 $1^\\circ\\text{{C}}$。从零刻线往下数 ${abs(val)}$ 格，也可从 ${lower}^\\circ\\text{{C}}$ 向上数 ${val - lower}$ 格，读数为 ${val}^\\circ\\text{{C}}$。",
        explanation_en=f"The readings on this scale decrease downward. Reading down from $0^\\circ\\text{{C}}$ gives ${val}^\\circ\\text{{C}}$.",
        steps_zh=(
            "先看相邻整刻度大小方向判零上还是零下",
            "零下温度应从 $0^\\circ\\text{C}$ 向下数格并加负号",
            f"准确读作 ${val}^\\circ\\text{{C}}$",
        ),
    )


def _jp_u03_t07_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        case_u = rng.choice(
            [
                (
                    "温度略高于冰点的空气中，呼气和水壶口附近都出现白雾",
                    "都是水蒸气遇冷液化成的小水滴",
                    "水蒸气把热量吸进来才变成小水滴",
                    "必须先凝华成冰再熔化才能形成",
                ),
                (
                    "密闭的白炽灯内，钨丝未熔化却逐渐变细，玻璃内壁有一层深色的钨",
                    "钨丝先升华成钨蒸气，再在玻璃壁上凝华成固态钨",
                    "钨丝先液化后凝固留在玻璃壁上",
                    "空气中的灰尘穿过玻璃进入灯内",
                ),
            ]
        )
        return kc_spec(
            stem_zh=f"{case_u[0]}。哪一项能解释这一现象？",
            stem_en="The solid filament of a sealed incandescent lamp thins without melting. How does a dark layer of tungsten form on the glass?"
            if "白炽灯" in case_u[0]
            else "What forms visible mist from breath and over a kettle spout in air just above freezing?",
            correct_zh=case_u[1],
            correct_en="Tungsten sublimes and deposits on the glass"
            if "白炽灯" in case_u[0]
            else "Water vapor condenses into tiny droplets",
            distractors_zh=[
                case_u[2],
                case_u[3],
                "既然玻璃壁上有固态钨，原来的固态钨就一定没有经历物态变化"
                if "白炽灯" in case_u[0]
                else "看到白色就能判定两处的雾都是固体",
            ],
            distractors_en=[
                "Tungsten liquefies and then freezes"
                if "白炽灯" in case_u[0]
                else "Vapor absorbs heat to form droplets",
                "Dust enters through the glass"
                if "白炽灯" in case_u[0]
                else "Both must first form ice crystals that then melt",
                "The deposit is solid, so tungsten never changed phase"
                if "白炽灯" in case_u[0]
                else "Both mists must be solid because they look white",
            ],
            misc_codes=(
                "jp_phase_change_heat_dir",
                "domain_boundary_omitted",
                "converse_confusion",
            ),
            explanation_zh="高温钨丝保持固态，少量钨吸热升华，钨蒸气又在较冷的内壁凝华放热。"
            if "白炽灯" in case_u[0]
            else "两处水蒸气冷却后液化放热，悬浮的小水滴散射光而形成白雾。",
            explanation_en="Solid tungsten sublimes and its vapor deposits on the cooler glass."
            if "白炽灯" in case_u[0]
            else "Water vapor cools and condenses, releasing heat. The droplets scatter light.",
            steps_zh=("辨认物质最初的状态", "检查中间过程与最后观察到的状态", case_u[1]),
        )
    case = rng.choice(
        [
            (
                "水蒸气在低于冰点的草叶上直接形成白霜",
                "凝华，放热",
                "水蒸气凝华，吸热",
                "白霜就是肉眼可见的气态水蒸气",
            ),
            (
                "干冰周围由悬浮小水滴组成的白雾",
                "空气中的水蒸气遇冷液化，放热",
                "水蒸气吸热液化成雾滴",
                "气态二氧化碳本身就是白雾",
            ),
        ]
    )
    return kc_spec(
        stem_zh=f"“{case[0]}”这一现象中，哪项分析正确？",
        stem_en="What forms frost directly from water vapor on a subzero leaf?"
        if "白霜" in case[0]
        else "What forms the visible fog of tiny water droplets near dry ice?",
        correct_zh=case[1],
        correct_en="Deposition, releasing heat"
        if "白霜" in case[0]
        else "Water vapor condenses, releasing heat",
        distractors_zh=[
            case[2],
            case[3],
            "要形成这种霜，叶面必须先有液态露珠"
            if "白霜" in case[0]
            else "必须先把二氧化碳变成液态，才有可能看到雾滴",
        ],
        distractors_en=[
            "Deposition absorbing heat"
            if "白霜" in case[0]
            else "Water vapor condenses and absorbs heat",
            "Frost is visible gaseous water"
            if "白霜" in case[0]
            else "The fog is gaseous carbon dioxide itself",
            "Liquid dew must form first"
            if "白霜" in case[0]
            else "Liquid carbon dioxide must form first",
        ],
        misc_codes=(
            "jp_phase_change_heat_dir",
            "jp_white_vapor_gas_err",
            "domain_boundary_omitted",
        ),
        explanation_zh="水蒸气在叶面直接转为固态冰晶，凝华放热。"
        if "白霜" in case[0]
        else "干冰升华吸热，附近的水蒸气遇冷液化放热，形成雾滴。",
        explanation_en="Frost forms directly from water vapor by deposition, releasing heat."
        if "白霜" in case[0]
        else "Dry ice absorbs heat as it sublimes. Cooling causes nearby water vapor to condense and release heat.",
        steps_zh=(
            "先认清要解释的是哪种物质，尤其要分清气态的水与可见的小水滴。",
            "比较这种物质变化前后的状态，再判断能量传递方向。",
            "水蒸气在叶面直接转为固态冰晶，凝华放热。"
            if "白霜" in case[0]
            else "干冰升华吸热，附近的水蒸气遇冷液化放热，形成雾滴。",
        ),
    )


def _jp_u04_t04_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    height = rng.choice([1.6, 1.7, 1.8])
    d1 = rng.choice([2, 3])
    d2 = 1
    if unseen:
        # Clock reflection or mirror moving away by v!
        v_obj = rng.choice([1.5, 2.0])
        return kc_spec(
            stem_zh=f"一人正对竖直平面镜站立，若平面镜以 ${v_obj:g}\\text{{ m/s}}$ 的速度沿垂直镜面的水平方向远离静止的人，则人在镜中的像相对于人移动的速度及像的大小变化是：",
            stem_en=f"A vertical plane mirror moves along its normal away from a stationary person at ${v_obj:g}\\text{{ m/s}}$. Find the image's speed relative to the person and size change:",
            correct_zh=f"像以 ${2 * v_obj:g}\\text{{ m/s}}$ 远离人，像的大小始终不变",
            correct_en=f"Image recedes at ${2 * v_obj:g}\\text{{ m/s}}$ relative to person; size unchanged",
            distractors_zh=[
                f"像以 ${v_obj:g}\\text{{ m/s}}$ 远离人，像的大小保持不变",
                f"像以 ${2 * v_obj:g}\\text{{ m/s}}$ 远离人，像的大小逐渐变小",
                "像相对人静止不动，因为人不主动走动，像就绝不可能移动",
            ],
            distractors_en=[
                f"Recedes at ${v_obj:g}$ m/s, size unchanged",
                f"Recedes at ${2 * v_obj:g}$ m/s, shrinks",
                "The image cannot move if the person stands still",
            ],
            misc_codes=(
                "jp_rel_motion_ref_swap",
                "jp_plane_mirror_size_err",
                "domain_boundary_omitted",
            ),
            explanation_zh=f"平面镜远离人移动 $\\Delta d$ 时，像距也增大 $\\Delta d$，故像到人的距离共增大 $2\\Delta d$，像相对人退离速度为 $2v = {2 * v_obj:g}\\text{{ m/s}}$，且像始终与人等大。",
            explanation_en=f"When the mirror shifts $\\Delta d$, object-to-image distance grows by $2\\Delta d$, so speed is $2v = {2 * v_obj:g}$ m/s; size never changes.",
            steps_zh=(
                "把镜子移动前后的镜面位置都画出来。人相对地面不动。",
                "分别标出两次成像时像与镜面的距离。求像相对人的速度，应比较哪段距离的变化？",
                f"平面镜远离人移动 $\\Delta d$ 时，像距也增大 $\\Delta d$，故像到人的距离共增大 $2\\Delta d$，像相对人退离速度为 $2v = {2 * v_obj:g}\\text{{ m/s}}$，且像始终与人等大。",
            ),
        )
    return kc_spec(
        stem_zh=f"身高 ${height:.1f}\\text{{ m}}$ 的同学站在平面镜前 ${d1}\\text{{ m}}$ 处，若他垂直于镜面走近 ${d2}\\text{{ m}}$，则他在镜中所成像的大小及像到镜面的距离变化为：",
        stem_en=f"A ${height:.1f}\\text{{ m}}$ student stands ${d1}\\text{{ m}}$ from a vertical plane mirror and walks ${d2}\\text{{ m}}$ closer along its normal. Find the image size and distance to mirror:",
        correct_zh=f"像的大小不变，仍为 ${height:.1f}\\text{{ m}}$，像距变为 ${d1 - d2}\\text{{ m}}$",
        correct_en=f"Image size remains ${height:.1f}\\text{{ m}}$; image distance becomes ${d1 - d2}\\text{{ m}}$",
        distractors_zh=[
            f"像高变为 ${2 * height:g}\\text{{ m}}$，像距变为 ${d1 - d2}\\text{{ m}}$",
            f"像高仍为 ${height:.1f}\\text{{ m}}$，像距仍为 ${d1}\\text{{ m}}$",
            f"像高变为 ${height / 2:g}\\text{{ m}}$，人像间距就是像距，像距为 ${2 * (d1 - d2)}\\text{{ m}}$",
        ],
        distractors_en=[
            f"Image height becomes ${2 * height:g}\\text{{ m}}$, image distance becomes ${d1 - d2}$ m",
            f"Image height remains ${height:.1f}\\text{{ m}}$, image distance remains ${d1}$ m",
            f"Image height becomes ${height / 2:g}\\text{{ m}}$, and image distance equals its separation of ${2 * (d1 - d2)}\\text{{ m}}$ from the person",
        ],
        misc_codes=(
            "jp_plane_mirror_size_err",
            "jp_rel_motion_ref_swap",
            "domain_boundary_omitted",
        ),
        explanation_zh=f"平面镜成像特点“等大、等距、正立、虚像”：像的大小始终等于物体自身大小 ${height:.1f}\\text{{ m}}$，不随物距变化（走近显得“变大”只是视角变化错觉）；像到镜面距离等于物距 ${d1 - d2}\\text{{ m}}$。",
        explanation_en=f"Plane mirror images are virtual, upright, same size (${height:.1f}$ m) regardless of distance, and equidistant (${d1 - d2}$ m).",
        steps_zh=(
            "在镜面两侧标出人和像的位置，将物距、像距和像高分开。",
            "人走近后，重新计算人到镜面的垂直距离。视角改变能否说明像高改变？",
            f"平面镜成像特点“等大、等距、正立、虚像”：像的大小始终等于物体自身大小 ${height:.1f}\\text{{ m}}$，不随物距变化（走近显得“变大”只是视角变化错觉）；像到镜面距离等于物距 ${d1 - d2}\\text{{ m}}$。",
        ),
    )


def _jp_u04_t08_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    f = rng.choice([10, 12, 15])
    u = int(1.5 * f)  # inside (f, 2f)
    if unseen:
        return kc_spec(
            stem_zh=f"在探究凸透镜成像时，烛焰离透镜 $u = {2 * f}\\text{{ cm}}$，光屏上恰好得到倒立、等大的清晰实像。该透镜的焦距是多少？改放在 $u = {f - 3}\\text{{ cm}}$ 处时成什么像？",
            stem_en=f"A candle at $u={2 * f}\\text{{ cm}}$ forms an inverted same-size real image on a screen. Find $f$ and the image if moved to $u={f - 3}\\text{{ cm}}$:",
            correct_zh=f"$f = {f}\\text{{ cm}}$；正立、放大的虚像",
            correct_en=f"$f={f}\\text{{ cm}}$; upright magnified virtual image",
            distractors_zh=[
                f"$f = {2 * f}\\text{{ cm}}$；倒立、缩小的实像",
                f"$f = {f}\\text{{ cm}}$；倒立、放大的实像",
                f"$f = {f // 2}\\text{{ cm}}$；正立、缩小的虚像",
            ],
            distractors_en=[
                f"$f={2 * f}$ cm; inverted diminished real",
                f"$f={f}$ cm; inverted magnified real",
                f"$f={f // 2}$ cm; upright diminished virtual",
            ],
            misc_codes=(
                "domain_boundary_omitted",
                "jp_convex_lens_focal_err",
                "formula_misapplied",
            ),
            explanation_zh=f"成倒立等大实像时 $u = 2f = {2 * f}\\text{{ cm}} \\implies f = {f}\\text{{ cm}}$；当物距变为 ${f - 3}\\text{{ cm}} < f$ 时，成正立、放大的虚像（放大镜原理，虚像无法呈现在光屏上）。",
            explanation_en=f"Same-size real image occurs at $u=2f={2 * f}$ cm, giving $f={f}$ cm; at $u={f - 3}<f$, an upright virtual image forms.",
            steps_zh=(
                "先根据等大实像的条件找出焦距与原物距的关系。",
                "把新物距和焦距比较，再区分光屏接收与直接观察。",
                f"成倒立等大实像时 $u = 2f = {2 * f}\\text{{ cm}} \\implies f = {f}\\text{{ cm}}$；当物距变为 ${f - 3}\\text{{ cm}} < f$ 时，成正立、放大的虚像（放大镜原理，虚像无法呈现在光屏上）。",
            ),
        )
    return kc_spec(
        stem_zh=f"已知某凸透镜焦距 $f = {f}\\text{{ cm}}$，将点燃的蜡烛放在距凸透镜 $u = {u}\\text{{ cm}}$ 处，调节光屏直到出现清晰像。此时成像性质及生活应用对应正确的是：",
        stem_en=f"A convex lens has focal length $f={f}\\text{{ cm}}$ and object distance $u={u}\\text{{ cm}}$. What image forms and which device uses this?",
        correct_zh="倒立、放大的实像；投影仪 / 幻灯机（$f < u < 2f$）",
        correct_en="Inverted, magnified real image; projector ($f < u < 2f$)",
        distractors_zh=[
            "倒立、缩小的实像；照相机（$u > 2f$）",
            "正立、放大的虚像；出射光发散，作放大镜（$u < f$）",
            "倒立、等大的实像；测焦距（$u = 2f$）",
        ],
        distractors_en=[
            "Inverted diminished real image, camera ($u > 2f$)",
            "Upright magnified virtual image, magnifier with diverging output rays ($u < f$)",
            "Inverted same-size real image, measuring focal length ($u = 2f$)",
        ],
        misc_codes=(
            "jp_convex_lens_focal_err",
            "jp_lens_converge_diverge_err",
            "domain_boundary_omitted",
        ),
        explanation_zh=f"由 $f={f}\\text{{ cm}}$ 得 $2f={2 * f}\\text{{ cm}}$，物距 $u={u}\\text{{ cm}}$ 满足 $f < u < 2f$，故成倒立、放大的实像（像距 $v > 2f$），应用为投影仪。",
        explanation_en=f"Since $f={f} < u={u} < 2f={2 * f}$, the convex lens forms an inverted magnified real image (projector).",
        steps_zh=(
            f"先算出 $f={f}\\text{{ cm}}$ 与 $2f={2 * f}\\text{{ cm}}$",
            f"定位 $u={u}\\text{{ cm}}$ 落在 $f < u < 2f$ 区间",
            "匹配倒立放大实像及投影仪",
        ),
    )


def _jp_u04_t11_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    eye = rng.choice(["近视眼", "远视眼"])
    is_myopia = "近" in eye
    if unseen:
        # Compare lens effect before vs after adding spectacles in lab simulation!
        lens_type = rng.choice(["加一片近视镜片（凹透镜）", "加一片远视镜片（凸透镜）"])
        is_conc = "近视" in lens_type
        return kc_spec(
            stem_zh=f"光从左向右通过模拟眼球的凸透镜，在光屏上成清晰实像。紧贴透镜前侧{lens_type}，物距不变，组合后仍成实像。光屏应怎样移动才能再次接到清晰像？",
            stem_en=f"Light travels left to right. Add a weak {'diverging' if is_conc else 'converging'} lens in contact with the eye model. The object is fixed and the image remains real. How should the screen move?",
            correct_zh="光屏应远离凸透镜向右移" if is_conc else "光屏应靠近凸透镜向左移",
            correct_en="Move screen away" if is_conc else "Move screen closer",
            distractors_zh=[
                "光屏应靠近凸透镜向左移" if is_conc else "光屏应远离凸透镜向右移",
                "光屏保持原地不动，仅像的大小会略微变化",
                "光屏上不再成实像，只能用眼睛透过透镜看虚像",
            ],
            distractors_en=[
                "Move screen closer" if is_conc else "Move screen away",
                "Screen stays fixed",
                "No real image can form",
            ],
            misc_codes=(
                "jp_myopia_hyperopia_lens_swap",
                "jp_lens_dynamic_dir_err",
                "jp_convex_lens_focal_err",
            ),
            explanation_zh="近视眼镜是凹透镜（对光线有发散作用，推迟会聚，像向后移故光屏需远离透镜）；远视镜片是凸透镜（提前会聚，像向前移故光屏需靠近透镜）。",
            explanation_en="Concave myopia glasses diverge rays (image shifts farther); convex hyperopia glasses converge rays (image shifts closer).",
            steps_zh=(
                "观察附加镜片使同一束入射光会聚得更快还是更慢。",
                "在物距不变且仍成实像时，对照新旧会聚点的位置确定光屏移动方向。",
                "光屏应远离凸透镜向右移" if is_conc else "光屏应靠近凸透镜向左移",
            ),
        )
    ans = (
        "相对眼轴长度折光过强，像成在视网膜前方；需戴凹透镜发散矫正"
        if is_myopia
        else "相对眼轴长度折光过弱，像成在视网膜后方；需戴凸透镜会聚矫正"
    )
    wrong = (
        "晶状体太薄像在视网膜后方；需戴凸透镜"
        if is_myopia
        else "晶状体太厚像在视网膜前方；需戴凹透镜"
    )
    return kc_spec(
        stem_zh=f"眼睛放松看远处，比较眼球的折光能力和眼轴长度，形成“{eye}”的成因及矫正应佩戴的透镜类型分别是：",
        stem_en=f"For a relaxed eye looking into the distance, which image location and correction describe {'myopia' if is_myopia else 'hyperopia'}?",
        correct_zh=ans,
        correct_en="Focus in front of retina, concave lens"
        if is_myopia
        else "Focus behind retina, convex lens",
        distractors_zh=[
            wrong,
            "凹透镜对光线有会聚作用",
            "调节放松时光线恰在视网膜上会聚，无须矫正",
        ],
        distractors_en=[
            "Focus behind retina, convex lens"
            if is_myopia
            else "Focus in front of retina, concave lens",
            "Concave lenses converge light",
            "Focus exactly on the retina without accommodation, no correction needed",
        ],
        misc_codes=(
            "jp_myopia_hyperopia_lens_swap",
            "jp_lens_converge_diverge_err",
            "domain_boundary_omitted",
        ),
        explanation_zh="看远处且调节放松时，近视眼的眼轴偏长或折光过强，焦点落在视网膜前，可用凹透镜矫正。远视眼的眼轴偏短或折光过弱，焦点偏后，可用凸透镜矫正。老视主要是年龄增长导致调节能力下降，和远视成因有别。",
        explanation_en="Myopia focuses light in front of the retina (needs concave diverging lens); hyperopia behind (convex lens). Presbyopia is an age-related decrease in accommodation.",
        steps_zh=(
            "比较眼睛放松时平行光会聚的位置和视网膜的位置。",
            "若要使会聚点移到视网膜上，需要入眼前的光束更会聚，还是更发散？",
            ans,
        ),
    )


def _jp_u05_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    weights = rng.choice([(50, 10), (20, 10, 5)])
    rider = rng.choice([2.4, 3.6])
    m_total = sum(weights) + rider
    weights_zh = "、".join(f"${w}\\text{{ g}}$" for w in weights)
    if unseen:
        # Swapped pans (right object, left weights) or forgotten rider zeroing!
        return kc_spec(
            stem_zh=f"托盘天平已归零调平，某同学误将物体放在右盘、砝码（{weights_zh}）放在左盘，游码左侧对齐 ${rider:.1f}\\text{{ g}}$ 时天平恰平衡。该物体的真实质量应为：",
            stem_en=f"On a correctly zeroed balance a student accidentally puts the object on the RIGHT pan and {sum(weights)} g weights on the LEFT pan, with rider at {rider:.1f} g. Find true object mass:",
            correct_zh=f"${sum(weights) - rider:.1f}\\text{{ g}}$",
            correct_en=f"${sum(weights) - rider:.1f}\\text{{ g}}$",
            distractors_zh=[
                f"${m_total:.1f}\\text{{ g}}$",
                f"${sum(weights):.1f}\\text{{ g}}$",
                f"${sum(weights) + rider * 2:.1f}\\text{{ g}}$",
            ],
            distractors_en=[
                f"${m_total:.1f}\\text{{ g}}$",
                f"${sum(weights):.1f}\\text{{ g}}$",
                f"${sum(weights) + rider * 2:.1f}\\text{{ g}}$",
            ],
            misc_codes=(
                "jp_balance_nut_dir_swap",
                "jp_reading_parallax_div_err",
                "formula_misapplied",
            ),
            explanation_zh=f"天平平衡恒有“左盘质量 = 右盘质量 + 游码示数”。放反后左盘是砝码，故 $m_\\text{{物}} = m_\\text{{码}} - m_\\text{{游}} = {sum(weights)} - {rider:.1f} = {sum(weights) - rider:.1f}\\text{{ g}}$。",
            explanation_en=f"Balance equation: $m_\\text{{left}} = m_\\text{{right}} + m_\\text{{rider}}$, so $m_\\text{{obj}} = {sum(weights)} - {rider:.1f} = {sum(weights) - rider:.1f}$ g.",
            steps_zh=(
                "先确认天平已调平，再辨认砝码和物体各在哪个托盘。",
                "游码右移的效果相当于给右盘加砝码。用克作单位列出两盘的平衡关系。",
                f"天平平衡恒有“左盘质量 = 右盘质量 + 游码示数”。放反后左盘是砝码，故 $m_\\text{{物}} = m_\\text{{码}} - m_\\text{{游}} = {sum(weights)} - {rider:.1f} = {sum(weights) - rider:.1f}\\text{{ g}}$。",
            ),
        )
    return kc_spec(
        stem_zh=f"使用已调平的托盘天平按“左物右码”称量矿石质量：右盘所加砝码有 {weights_zh}，标尺分度值为 $0.2\\text{{ g}}$，游码左侧边缘对齐 ${rider:.1f}\\text{{ g}}$ 刻度线，横梁平衡。矿石质量为：",
        stem_en=f"With the object on the left of a zeroed balance, weights on the right pan total {sum(weights)} g and the rider's left edge aligns at {rider:.1f} g. Both pans balance. Find the mass:",
        correct_zh=f"${m_total:.1f}\\text{{ g}}$",
        correct_en=f"${m_total:.1f}\\text{{ g}}$",
        distractors_zh=[
            f"${sum(weights) + rider + 0.4:.1f}\\text{{ g}}$",
            f"${sum(weights) - rider:.1f}\\text{{ g}}$",
            f"${sum(weights):.1f}\\text{{ g}}$",
        ],
        distractors_en=[
            f"${sum(weights) + rider + 0.4:.1f}\\text{{ g}}$",
            f"${sum(weights) - rider:.1f}\\text{{ g}}$",
            f"${sum(weights):.1f}\\text{{ g}}$",
        ],
        misc_codes=(
            "jp_balance_scale_mass_err",
            "jp_balance_nut_dir_swap",
            "jp_reading_parallax_div_err",
        ),
        explanation_zh=f"左物右码平衡时，物体质量 = 右盘砝码总质量 + 游码左侧所对刻度值 $= {sum(weights)} + {rider:.1f} = {m_total:.1f}\\text{{ g}}$（看游码左端而非右端）。",
        explanation_en=f"Left pan mass equals weights ({sum(weights)} g) plus rider's left edge ({rider:.1f} g) = {m_total:.1f} g.",
        steps_zh=(
            f"累加右盘砝码质量 {sum(weights)} g",
            f"读取游码左侧边缘刻度 {rider:.1f} g",
            f"相加得 {m_total:.1f} g",
        ),
    )


def _jp_u05_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    rho_gcm3 = rng.choice([0.8, 2.5, 2.7])
    rho_kgm3 = int(rho_gcm3 * 1000)
    vol_cm3 = rng.choice([100, 200])
    mass_g = int(rho_gcm3 * vol_cm3)
    if unseen:
        # Hollow vs solid check! Given mass and outer volume, compare average density with material density!
        v_outer = 250
        m_hollow = int(rho_gcm3 * 200)
        return kc_spec(
            stem_zh=f"一个由单一均匀材料制成的球质量为 ${m_hollow}\\text{{ g}}$、外形总体积为 ${v_outer}\\text{{ cm}}^3$，球内若有空腔，腔内气体质量不计。材料密度为 ${rho_kgm3}\\text{{ kg/m}}^3$。判断该球是空心还是实心及空心部分体积：",
            stem_en=f"A ball made of a single uniform material has mass ${m_hollow}\\text{{ g}}$ and outer volume ${v_outer}\\text{{ cm}}^3$ (material $\\rho={rho_kgm3}\\text{{ kg/m}}^3$). Neglect any mass in the cavity. Solid or hollow, and what cavity volume?",
            correct_zh=f"空心；空心部分体积 ${v_outer - 200}\\text{{ cm}}^3$",
            correct_en=f"Hollow; cavity ${v_outer - 200}\\text{{ cm}}^3$",
            distractors_zh=[
                f"实心；材料占 ${v_outer}\\text{{ cm}}^3$",
                f"空心；空心部分体积 ${200}\\text{{ cm}}^3$",
                f"实心；该材料密度应为 ${rho_gcm3}\\text{{ kg/m}}^3$",
            ],
            distractors_en=[
                f"Solid, the material occupies ${v_outer}\\text{{ cm}}^3$",
                f"Hollow, cavity ${200}\\text{{ cm}}^3$",
                f"Solid, density ${rho_gcm3}\\text{{ kg/m}}^3$",
            ],
            misc_codes=(
                "domain_boundary_omitted",
                "jp_ruler_zero_offset_miss",
                "jp_density_mass_unit_mix",
            ),
            explanation_zh=f"先把材料密度化为 ${rho_gcm3}\\text{{ g/cm}}^3$，算出材料体积 $V_\\text{{实}} = m/\\rho = {m_hollow}/{rho_gcm3} = 200\\text{{ cm}}^3 < {v_outer}\\text{{ cm}}^3$，故空心且 $V_\\text{{空}} = {v_outer - 200}\\text{{ cm}}^3$。",
            explanation_en=f"$V_\\text{{solid}} = m/\\rho = 200\\text{{ cm}}^3 < {v_outer}\\text{{ cm}}^3$, so cavity is ${v_outer - 200}\\text{{ cm}}^3$.",
            steps_zh=(
                f"换算材料密度为 ${rho_gcm3}\\text{{ g/cm}}^3$",
                "算实心部分体积 $V_\\text{实} = 200\\text{ cm}^3$",
                f"比较并求空心体积 ${v_outer - 200}\\text{{ cm}}^3$",
            ),
        )
    return kc_spec(
        stem_zh=f"某实心材料块的密度为 ${rho_gcm3}\\text{{ g/cm}}^3$，体积为 ${vol_cm3}\\text{{ cm}}^3$，则换算成国际单位的密度和该实心材料块的质量分别为：",
        stem_en=f"A uniform solid block has density ${rho_gcm3}\\text{{ g/cm}}^3$ and volume ${vol_cm3}\\text{{ cm}}^3$. Find density in $\\text{{kg/m}}^3$ and mass:",
        correct_zh=f"${rho_kgm3}\\text{{ kg/m}}^3$，质量 ${mass_g}\\text{{ g}}$",
        correct_en=f"${rho_kgm3}\\text{{ kg/m}}^3$, mass ${mass_g}\\text{{ g}}$",
        distractors_zh=[
            f"${rho_gcm3}\\text{{ kg/m}}^3$，质量 ${mass_g}\\text{{ g}}$",
            f"${rho_kgm3}\\text{{ kg/m}}^3$，质量 ${vol_cm3 / rho_gcm3:.1f}\\text{{ g}}$",
            f"${int(rho_gcm3 * 100)}\\text{{ kg/m}}^3$，质量 ${mass_g}\\text{{ kg}}$",
        ],
        distractors_en=[
            f"${rho_gcm3}\\text{{ kg/m}}^3$, mass ${mass_g}$ g",
            f"${rho_kgm3}\\text{{ kg/m}}^3$, mass ${vol_cm3 / rho_gcm3:.1f}$ g",
            f"${int(rho_gcm3 * 100)}\\text{{ kg/m}}^3$, mass ${mass_g}$ kg",
        ],
        misc_codes=("jp_density_mass_unit_mix", "formula_misapplied", "jp_si_area_vol_unit_err"),
        explanation_zh=f"$1\\text{{ g/cm}}^3 = 10^3\\text{{ kg/m}}^3$，故 ${rho_gcm3}\\text{{ g/cm}}^3 = {rho_kgm3}\\text{{ kg/m}}^3$；质量 $m = \\rho V = {rho_gcm3}\\times{vol_cm3} = {mass_g}\\text{{ g}}$。",
        explanation_en=f"$1\\text{{ g/cm}}^3 = 1000\\text{{ kg/m}}^3 \\implies {rho_kgm3}\\text{{ kg/m}}^3$; $m = \\rho V = {mass_g}$ g.",
        steps_zh=(
            "一克换成千克，分母中的一立方厘米也要换成立方米。",
            "可先用克和立方厘米算质量，再用国际单位制复核。",
            f"${rho_kgm3}\\text{{ kg/m}}^3$，质量 ${mass_g}\\text{{ g}}$",
        ),
    )


def _jp_u05_t05_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        case_liq = rng.choice(
            [
                (
                    "用倒出前称得的全部盐水质量除以倒入量筒的体积，倒出后烧杯内壁还挂着一些盐水",
                    "烧杯内壁挂液使倒入量筒体积偏小，导致测得盐水密度偏大",
                ),
                (
                    "用量筒测石块体积时，用靠眼睛一侧的刻度俯视读取石块完全浸没后的液面（放入前平视）",
                    "俯视读数使末体积偏大导致所测石块体积偏大，密度偏小",
                ),
            ]
        )
        is_salt = "盐水" in case_liq[0]
        return kc_spec(
            stem_zh=f"液体或固体密度测量误差分析：若实验中出现“{case_liq[0]}”，其他步骤均规范，则最终测得的密度值与真实值相比：",
            stem_en="Divide the initial brine mass by the volume poured into a cylinder. Some brine clings to the beaker. How is density biased?"
            if is_salt
            else "Read the cylinder at eye level before adding a stone, then from above after full immersion. How is density biased?",
            correct_zh=case_liq[1],
            correct_en="Measured density overestimated"
            if is_salt
            else "Measured density underestimated",
            distractors_zh=[
                "倒出后粘壁使测得体积偏大，密度偏小" if is_salt else "俯视使读数偏小，测得密度偏大",
                "因为只是少量残留或读数视角偏差，对密度没有影响",
                "测得体积偏小，故密度也偏小" if is_salt else "测得体积偏大，故密度也偏大",
            ],
            distractors_en=[
                "Measured density underestimated" if is_salt else "Measured density overestimated",
                "No bias",
                "Underestimated volume gives too low a density"
                if is_salt
                else "Overestimated volume gives too high a density",
            ],
            misc_codes=(
                "jp_density_exp_order_bias",
                "domain_boundary_omitted",
                "jp_formula_causal_reverse",
            ),
            explanation_zh="由 $\\rho = m/V$ 逐项定性判定误差方向：使用原有全部盐水的质量时，挂壁使 $V_\\text{测}$ 偏小故 $\\rho$ 偏大；俯视量筒读数偏大（高估 $V_2$）使 $V_\\text{石}$ 偏大故 $\\rho$ 偏小。",
            explanation_en="Track whether $m$ or $V$ is biased in $\\rho = m/V$: sticky residue lowers $V$ (raises $\\rho$); looking down over-reads $V$ (lowers $\\rho$).",
            steps_zh=(
                "先核对天平称得的质量和量筒量得的体积是否对应同一份物质。",
                "检查转移液体时有无残留，或画出读液面时的视线。用密度公式判断误差传到结果后偏向哪边。",
                case_liq[1],
            ),
        )
    case = rng.choice(
        ["先用量筒排水测矿石体积，再带着表面附着的水称质量", "量筒内水未完全淹没矿石就读体积"]
    )
    is_wet = "排水" in case
    ans = (
        "测得的质量偏大，从而导致测出的密度偏大"
        if is_wet
        else "测得的体积偏小，从而导致测出的密度偏大"
    )
    return kc_spec(
        stem_zh=f"测量不吸水矿石密度的实验中，某同学错误地采取“{case}”，其他操作均规范。这种失误对最终密度测量结果的影响是：",
        stem_en="A nonporous rock is weighed wet after measuring its volume by displacement. How is density biased?"
        if is_wet
        else "A nonporous rock is only partly immersed when its volume is measured by displacement. How is density biased?",
        correct_zh=ans,
        correct_en="Measured mass too large, density too high"
        if is_wet
        else "Volume too small, density too high",
        distractors_zh=[
            "测得的质量偏小，从而密度偏小",
            "称量方式会同时使质量和体积按相同比例变大，密度不变",
            "测得的质量偏大，但密度会偏小" if is_wet else "体积偏小，密度也偏小",
        ],
        distractors_en=[
            "Measured mass too low, density too low",
            "Mass and volume both increase in the same ratio, so the density is unchanged",
            "Mass too high but density too low" if is_wet else "Volume and density both too low",
        ],
        misc_codes=(
            "jp_density_exp_order_bias",
            "domain_boundary_omitted",
            "jp_formula_causal_reverse",
        ),
        explanation_zh="称量时附着的水也计入了质量，体积不变，密度被高估。"
        if is_wet
        else "未完全浸没时只测到浸入部分的体积。质量正确而分母偏小，密度被高估。",
        explanation_en="Water clinging to the rock raises the measured mass and density."
        if is_wet
        else "Partial immersion underestimates volume and overestimates density.",
        steps_zh=(
            "分析操作失误使 $m$ 或 $V$ 哪个量偏大/偏小",
            "代入 $\\rho = m/V$ 判定比值变化",
            "确认测量密度偏大",
        ),
    )


def _jp_u06_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    m = rng.choice([4, 6, 8])
    g = 10
    G = m * g
    if unseen:
        # Inverse solve + moon/earth invariance!
        G_earth = m * 10
        return kc_spec(
            stem_zh=f"某宇航员携带一台在地球上重为 ${G_earth}\\text{{ N}}$ 的科学仪器登月（地球 $g = 10\\text{{ N/kg}}$，月球表面 $g_\\text{{月}} \\approx \\frac{{1}}{{6}} g$），则该仪器在月球上的质量与所受月球重力分别为：",
            stem_en=f"An instrument weighing ${G_earth}\\text{{ N}}$ on Earth ($g=10\\text{{ N/kg}}$) is taken to the Moon ($g_\\text{{moon}} \\approx g/6$). Find its mass and Moon weight:",
            correct_zh=f"质量 ${m}\\text{{ kg}}$，月球重力约 ${fmt_frac(Fraction(G_earth, 6))}\\text{{ N}}$",
            correct_en=f"Mass ${m}\\text{{ kg}}$, Moon weight about ${fmt_frac(Fraction(G_earth, 6))}\\text{{ N}}$",
            distractors_zh=[
                f"质量 ${fmt_frac(Fraction(m, 6))}\\text{{ kg}}$，月球重力约 ${fmt_frac(Fraction(G_earth, 6))}\\text{{ N}}$",
                f"质量 ${m}\\text{{ kg}}$，月球重力仍为 ${G_earth}\\text{{ N}}$",
                f"质量 ${m}\\text{{ g}}$，月球重力约 ${fmt_frac(Fraction(G_earth, 6))}\\text{{ N}}$",
            ],
            distractors_en=[
                f"Mass ${fmt_frac(Fraction(m, 6))}$ kg, Moon weight about ${fmt_frac(Fraction(G_earth, 6))}$ N",
                f"Mass ${m}$ kg, Moon weight still ${G_earth}$ N",
                f"Mass ${m}$ g, Moon weight about ${fmt_frac(Fraction(G_earth, 6))}$ N",
            ],
            misc_codes=(
                "jp_balance_scale_mass_err",
                "jp_gravity_dir_mass_mix",
                "jp_si_area_vol_unit_err",
            ),
            explanation_zh=f"质量不随地理位置改变：$m = G/g = {G_earth}/10 = {m}\\text{{ kg}}$；月球重力约为地球上的 $1/6$，即 ${fmt_frac(Fraction(G_earth, 6))}\\text{{ N}}$。",
            explanation_en=f"Mass $m={m}$ kg is invariant; Moon weight is about $G_\\text{{Earth}}/6 = {fmt_frac(Fraction(G_earth, 6))}$ N.",
            steps_zh=(
                "先根据地球上的重力和当地的 $g$ 求质量。",
                "物体移到月球后，物质的多少和单位质量受到的重力分别怎样变化？",
                f"质量 ${m}\\text{{ kg}}$，月球重力约 ${fmt_frac(Fraction(G_earth, 6))}\\text{{ N}}$",
            ),
        )
    return kc_spec(
        stem_zh=f"取 $g = 10\\text{{ N/kg}}$，质量为 ${m}\\text{{ kg}}$ 的物体所受重力大小及其与质量的关系分别是：",
        stem_en=f"With $g = 10\\text{{ N/kg}}$, find the weight of a ${m}\\text{{ kg}}$ object and the correct relation between weight and mass:",
        correct_zh=f"$G = {G}\\text{{ N}}$；物体所受重力跟它的质量成正比",
        correct_en=f"$G = {G}\\text{{ N}}$; weight is proportional to mass",
        distractors_zh=[
            f"$G = {G}\\text{{ N}}$；同一物体移到重力较小的地方时质量也会按比例减小",
            f"$G = {m / g:.1f}\\text{{ N}}$；重力应由质量除以每千克物体所受重力得到",
            f"$G = {G}\\text{{ kg}}$；重力和质量是同一个物理量",
        ],
        distractors_en=[
            f"$G = {G}\\text{{ N}}$; moving the object to a lower-gravity location decreases its mass proportionally",
            f"$G = {m / g:.1f}\\text{{ N}}$ by dividing mass by the weight per kilogram",
            f"$G = {G}\\text{{ kg}}$ because weight and mass are the same quantity",
        ],
        misc_codes=("jp_balance_scale_mass_err", "formula_misapplied", "jp_gravity_dir_mass_mix"),
        explanation_zh=f"重力 $G = mg = {m}\\times 10 = {G}\\text{{ N}}$，方向竖直向下。在同一地点，重力与质量成正比。改变地点可能改变重力，但不改变物体的质量。",
        explanation_en=f"$G = mg = {G}$ N; at fixed $g$, weight is proportional to mass. Moving to a different location leaves mass unchanged.",
        steps_zh=(
            "先分清题目给的是质量还是重力，写出本地的 $g$。",
            "保持地点不变，比较单位质量受到的重力。最后检查结果的单位。",
            f"$G = {G}\\text{{ N}}$；物体所受重力跟它的质量成正比",
        ),
    )


def _jp_u06_t07_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    obj = rng.choice(["静止在水平桌面上的物理课本", "静止在水平讲桌上的黑板擦"])
    if unseen:
        # Action-reaction pair identification!
        return kc_spec(
            stem_zh=f"对于“{obj}”，关于其中涉及的一对相互作用力及“惯性与力”辨析，下列说法正确的是：",
            stem_en=f"For {'a textbook' if '课本' in obj else 'an eraser'} at rest on a level desk, which statement about action and reaction or inertia holds?",
            correct_zh="物体对桌面的压力和桌面对物体的支持力是一对相互作用力，两者永远同时产生、等大反向",
            correct_en="The forces of the object on the table and the table on the object arise together and are equal and opposite",
            distractors_zh=[
                "物体对桌面的压力和物体受到的重力作用在同一物体上，是一对相互作用力",
                "物体静止时惯性为零，运动越快惯性越大",
                "地球对物体的重力就是物体压桌面的力",
            ],
            distractors_en=[
                "Weight and the force on the table act on the same object and form an action-reaction pair",
                "Inertia is zero at rest and increases with speed",
                "Weight and the force exerted by the object on the table are the same force",
            ],
            misc_codes=(
                "jp_action_reaction_vs_balance",
                "jp_inertia_speed_depend",
                "jp_gravity_dir_mass_mix",
            ),
            explanation_zh="相互作用力作用在两个互为施力/受力的不同物体上（如压桌面与支物体）；一切物体任何状态下都有惯性；静止时支持力等于重力。",
            explanation_en="Action-reaction pairs act on two different interacting bodies; inertia exists at rest as well as in motion.",
            steps_zh=(
                "把接触处的两个物体分开，各画出对方施加的力。",
                "检查这一对力的施力物体与受力物体是否互换。惯性属于物体的性质。",
                "物体对桌面的压力和桌面对物体的支持力是一对相互作用力，两者永远同时产生、等大反向",
            ),
        )
    return kc_spec(
        stem_zh=f"关于“{obj}”所涉及的受力分析，下列哪一组力构成一对平衡力？",
        stem_en=f"For {'a textbook' if '课本' in obj else 'an eraser'} at rest on a level desk, which pair balances?",
        correct_zh="物体所受的重力和桌面对物体的支持力",
        correct_en="Weight of the object and normal support force on the object",
        distractors_zh=[
            "物体对桌面的压力和桌面对物体的支持力",
            "物体所受的重力和地球施加的竖直向上支持力",
            "物体受到的支持力和由惯性施加的向下推力",
        ],
        distractors_en=[
            "Normal force by object on table and by table on object",
            "Weight and an upward supporting force exerted by Earth itself",
            "Normal support and a downward push exerted by inertia",
        ],
        misc_codes=(
            "jp_action_reaction_vs_balance",
            "jp_gravity_dir_mass_mix",
            "jp_inertia_force_miscon",
        ),
        explanation_zh="一对平衡力必须“同物、等大、反向、共线”。物体给桌面的压力作用在桌面上。物体的重力来自地球，支持力来自桌面，惯性不会额外施力。",
        explanation_en="Balanced forces act on the SAME object; action-reaction pairs act on TWO different objects.",
        steps_zh=(
            "只给静止在桌上的物体画受力图，标出每个力的施力物体。",
            "平衡力必须作用在同一物体上，还要核对大小、方向和作用线。",
            "物体受到的重力与桌面给它的支持力等大、反向且共线。物体对桌面的压力作用在桌面上，不能画在物体的受力图里。",
        ),
    )


def _jp_u06_t09_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    push1 = rng.choice([20, 30, 40])
    push2 = push1 + 15
    if unseen:
        # Kinetic friction invariance under increased pull!
        f_k = rng.choice([12, 16, 24])
        f_inc = f_k + 8
        return kc_spec(
            stem_zh=f"用 ${f_k}\\text{{ N}}$ 的水平拉力拉着木块在水平木板上做匀速直线运动，水平方向只计拉力与摩擦力。若瞬间把水平拉力增大到 ${f_inc}\\text{{ N}}$（接触面与木块重力均未改变，忽略速度对滑动摩擦力的影响），在木块加速滑行过程中木块受到的滑动摩擦力大小为：",
            stem_en=f"Assume speed-independent kinetic friction. On a fixed level board a block slides at constant speed. Only friction and a horizontal pull act along its path. The pull is ${f_k}\\text{{ N}}$. The pull is increased in the same direction, with the surfaces unchanged, to ${f_inc}\\text{{ N}}$. What is the magnitude of kinetic friction during the resulting acceleration?",
            correct_zh=f"${f_k}\\text{{ N}}$",
            correct_en=f"${f_k}\\text{{ N}}$",
            distractors_zh=[
                f"${f_inc}\\text{{ N}}$",
                f"${f_inc - f_k}\\text{{ N}}$",
                f"${f_k + f_inc}\\text{{ N}}$",
            ],
            distractors_en=[
                f"${f_inc}$ N",
                f"${f_inc - f_k}$ N",
                f"${f_k + f_inc}$ N",
            ],
            misc_codes=(
                "jp_static_fric_vs_push",
                "jp_action_reaction_vs_balance",
                "formula_misapplied",
            ),
            explanation_zh=f"匀速滑行时二力平衡得出 $f_\\text{{滑}} = {f_k}\\text{{ N}}$；拉力增为 ${f_inc}\\text{{ N}}$ 后物体做加速运动，但压力和接触面粗糙程度均不变，滑动摩擦力仍为 ${f_k}\\text{{ N}}$。",
            explanation_en=f"At constant speed the two horizontal forces balance. The stronger pull changes neither the normal force nor the surfaces, so kinetic friction stays at ${f_k}$ N.",
            steps_zh=(
                "用匀速阶段的受力平衡确定原来的滑动摩擦力。",
                "拉力改变后，支持力和接触面的粗糙程度是否改变？加速时还能用水平二力平衡吗？",
                f"依题设滑动摩擦力仍为 ${f_k}\\text{{ N}}$。增加的拉力使合力不再为零。",
            ),
        )
    return kc_spec(
        stem_zh=f"某同学用 ${push1}\\text{{ N}}$ 的水平推力推水平地面上的大木箱，木箱静止未动；改用 ${push2}\\text{{ N}}$ 的水平推力时木箱仍未推动。水平方向只考虑推力和地面摩擦力。这两种情况下木箱受到地面的静摩擦力大小分别为：",
        stem_en=f"On a level floor, only the push and friction act horizontally. A horizontal push of ${push1}\\text{{ N}}$ fails to move a crate, and ${push2}\\text{{ N}}$ also fails. Find the static friction in both cases:",
        correct_zh=f"${push1}\\text{{ N}}$ 和 ${push2}\\text{{ N}}$",
        correct_en=f"${push1}\\text{{ N}}$ and ${push2}\\text{{ N}}$",
        distractors_zh=[
            f"大于 ${push1}\\text{{ N}}$ 和大于 ${push2}\\text{{ N}}$",
            f"按同一滑动摩擦力计算，两次都是 ${push1}\\text{{ N}}$",
            "$0\\text{ N}$ 和 $0\\text{ N}$",
        ],
        distractors_en=[
            f"Greater than ${push1}$ N and greater than ${push2}$ N",
            f"Treat friction as kinetic in both cases, giving ${push1}$ N each time",
            "0 N and 0 N",
        ],
        misc_codes=(
            "jp_static_fric_vs_push",
            "jp_kinetic_fric_speed_area",
            "jp_action_reaction_vs_balance",
        ),
        explanation_zh=f"木箱均处于静止平衡状态，水平方向合外力为零，故这两次静摩擦力分别与水平推力二力平衡：$f_1 = {push1}\\text{{ N}}, f_2 = {push2}\\text{{ N}}$。",
        explanation_en=f"Since the crate stays at rest, horizontal equilibrium forces $f = F_\\text{{push}}$ in both cases: ${push1}$ N and greater than ${push2}$ N.",
        steps_zh=(
            "分别画出两次推箱时的水平受力图，注意两次的运动状态。",
            "每一次静止时水平方向的合力应为多少？判定实际摩擦力前，先区分它和最大静摩擦力。",
            f"木箱均处于静止平衡状态，水平方向合外力为零，故这两次静摩擦力分别与水平推力二力平衡：$f_1 = {push1}\\text{{ N}}, f_2 = {push2}\\text{{ N}}$。",
        ),
    )


def _jp_u07_t01_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    m = rng.choice([6, 8, 12])
    area_cm2 = rng.choice([200, 400])
    # g = 10 -> F = 10*m, S = area_cm2 * 1e-4 -> p = 10*m / (area_cm2 * 1e-4)
    p_pa = int(round((m * 10) / (area_cm2 * 1e-4)))
    if unseen:
        # Inverse solve: given pressure p and area in cm^2, find mass m!
        return kc_spec(
            stem_zh=f"取 $g = 10\\text{{ N/kg}}$，一长方体石块静止在水平地面上，下方有两个相同的承重面，与地面总接触面积为 ${area_cm2}\\text{{ cm}}^2$，测得它对地面的压强为 ${p_pa}\\text{{ Pa}}$。该石块的质量为：",
            stem_en=f"A stone block rests on a level floor on two identical faces with a total area of ${area_cm2}\\text{{ cm}}^2$ exerting ${p_pa}\\text{{ Pa}}$ ($g=10$). Find its mass:",
            correct_zh=f"${m}\\text{{ kg}}$",
            correct_en=f"${m}\\text{{ kg}}$",
            distractors_zh=[
                f"${m * 10}\\text{{ kg}}$",
                f"${m * 100}\\text{{ kg}}$",
                f"${m * 2}\\text{{ kg}}$",
            ],
            distractors_en=[
                f"${m * 10}\\text{{ kg}}$",
                f"${m * 100}\\text{{ kg}}$",
                f"${m * 2}\\text{{ kg}}$",
            ],
            misc_codes=(
                "jp_gravity_dir_mass_mix",
                "jp_si_area_vol_unit_err",
                "jp_solid_pressure_area_err",
            ),
            explanation_zh=f"先换算面积 $S = {area_cm2}\\times 10^{{-4}}\\text{{ m}}^2$，算出重力 $G = F = pS = {p_pa}\\times {area_cm2 * 1e-4:g} = {m * 10}\\text{{ N}}$，再除以 $g=10$ 得质量 $m = {m}\\text{{ kg}}$。",
            explanation_en=f"$S = {area_cm2 * 1e-4:g}\\text{{ m}}^2$, $F = pS = {m * 10}$ N, so $m = {m}$ kg.",
            steps_zh=(
                f"换算面积 ${area_cm2}\\text{{ cm}}^2 = {area_cm2 * 1e-4:g}\\text{{ m}}^2$",
                f"算压力 $F = pS = {m * 10}\\text{{ N}}$",
                f"由 $m = G/g$ 得 ${m}\\text{{ kg}}$",
            ),
        )
    return kc_spec(
        stem_zh=f"取 $g = 10\\text{{ N/kg}}$，一重物质量为 ${m}\\text{{ kg}}$，静止放在水平桌面上，两个相同支脚与桌面的总接触面积为 ${area_cm2}\\text{{ cm}}^2$，则重物对桌面的压强为：",
        stem_en=f"With $g=10\\text{{ N/kg}}$, a ${m}\\text{{ kg}}$ block rests on a horizontal table on two identical feet with a total area of ${area_cm2}\\text{{ cm}}^2$. Find the pressure on the table:",
        correct_zh=f"${p_pa}\\text{{ Pa}}$",
        correct_en=f"${p_pa}\\text{{ Pa}}$",
        distractors_zh=[
            f"${p_pa * 2}\\text{{ Pa}}$",
            f"${p_pa / 10000:g}\\text{{ Pa}}$",
            f"${p_pa // 10}\\text{{ Pa}}$",
        ],
        distractors_en=[
            f"${p_pa * 2}\\text{{ Pa}}$",
            f"${p_pa / 10000:g}\\text{{ Pa}}$",
            f"${p_pa // 10}\\text{{ Pa}}$",
        ],
        misc_codes=(
            "jp_solid_pressure_area_err",
            "jp_si_area_vol_unit_err",
            "jp_gravity_dir_mass_mix",
        ),
        explanation_zh=f"先算压力 $F = G = mg = {m}\\times 10 = {m * 10}\\text{{ N}}$；再把面积换算成 $\\text{{m}}^2$：$S = {area_cm2}\\times 10^{{-4}}\\text{{ m}}^2$；代入 $p = F/S = {p_pa}\\text{{ Pa}}$。",
        explanation_en=f"$F={m * 10}$ N, $S={area_cm2}\\times 10^{{-4}}\\text{{ m}}^2$, so $p=F/S={p_pa}$ Pa.",
        steps_zh=(
            f"算压力 $F = mg = {m * 10}\\text{{ N}}$",
            f"换算面积 ${area_cm2}\\text{{ cm}}^2 = {area_cm2 * 1e-4:g}\\text{{ m}}^2$（乘 $10^{{-4}}$）",
            f"算压强 $p = F/S = {p_pa}\\text{{ Pa}}$",
        ),
    )


def _jp_u07_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    cut = rng.choice(
        ["竖直切去右侧一半", "沿一对相对侧面的对应对角线斜切，取走上方三棱柱，保留完整底面"]
    )
    is_vert = "竖直" in cut
    if unseen:
        # Compare two different-height or horizontal cut!
        h_cut = rng.choice(["沿高度中点水平切掉上半块", "在侧面竖直切去三分之一"])
        is_horiz = "水平" in h_cut
        ans_u = (
            "压强减半，砖重减半而底面积不变"
            if is_horiz
            else "压强不变，砖重和底面积都剩下原来的三分之二"
        )
        return kc_spec(
            stem_zh=f"将放在水平地面上的均质长方体砖块“{h_cut}”，哪一项对剩余部分施加的平均压强及理由都判断正确？",
            stem_en=f"A uniform brick rests on a level floor. Remove {'the top half horizontally' if is_horiz else 'one third by a vertical cut'}. Which statement about the mean pressure on the floor gives both the correct change and the correct reason?",
            correct_zh=ans_u,
            correct_en="Pressure halves because weight halves at fixed base area"
            if is_horiz
            else "Pressure stays the same because weight and base area both fall to two thirds",
            distractors_zh=[
                "压强不变，砖重和底面积都减半"
                if is_horiz
                else "压强变为原来的三分之二，砖重减少而底面积不变",
                "压强增大，切去部分使底面积减小，压力不变",
                "压强不变，仅由砖的材质决定，与切法无关",
            ],
            distractors_en=[
                "Pressure stays the same because weight and base area both halve"
                if is_horiz
                else "Pressure falls to two thirds as the weight falls with no change in base area",
                "Pressure increases because base area decreases at fixed force",
                "Pressure is unchanged since only the material determines pressure",
            ],
            misc_codes=(
                "jp_solid_cut_pressure_err",
                "jp_solid_pressure_area_err",
                "jp_formula_causal_reverse",
            ),
            explanation_zh="水平切割时底面积 $S$ 不变、高度 $h$ 减半，由 $p = \\rho gh$ 或 $p = F/S$ 均知压强减半；竖直切割时高度 $h$ 与密度 $\\rho$ 不变，压强不变。",
            explanation_en="Horizontal cut halves height $h$ (so $p=\\rho gh$ halves); vertical cut keeps $h$ constant (so $p$ stays constant).",
            steps_zh=("判断水平切还是竖直切", "分别比较切割前后的压力和底面积", f"结论：{ans_u}"),
        )
    ans = "压强不变，压力与接触面积同时减半" if is_vert else "压强减半，压力减半且接触面积不变"
    return kc_spec(
        stem_zh=f"一个质地均匀的正方体金属块放在水平地面上，若将其{cut}，哪一项对剩余部分施加的平均压强及理由都判断正确？",
        stem_en=f"From a uniform cube on a level floor remove {'half with a vertical cut' if is_vert else 'the upper triangular prism by cutting along corresponding diagonals on opposite side faces'}. Which statement about the mean pressure on the floor gives both the correct change and the correct reason?",
        correct_zh=ans,
        correct_en="Pressure unchanged, force and contact area both halve"
        if is_vert
        else "Pressure halved, force halves at fixed contact area",
        distractors_zh=[
            "压强减半，底面积不变，压力减半" if is_vert else "压强不变，底面积与重量同时减半",
            "压强加倍，因为压力不变而接触面积减半",
            "压强不变，因为同一材料的压强是固定值",
        ],
        distractors_en=[
            "Pressure halved, force halves at fixed base area"
            if is_vert
            else "Pressure unchanged, base area and weight both halve",
            "Pressure doubled, force stays fixed as the contact area halves",
            "Pressure unchanged, pressure is a fixed property of the material",
        ],
        misc_codes=(
            "jp_solid_cut_pressure_err",
            "jp_solid_pressure_area_err",
            "jp_formula_causal_reverse",
        ),
        explanation_zh="均匀柱体竖直切割时压力 $F$ 和接触面积 $S$ 同比例减小，故 $p = F/S$（或 $p=\\rho gh$）保持不变；斜切拿走上块则底面积 $S$ 不变而压力 $F$ 减半，压强减半。",
        explanation_en="Vertical cut reduces F and S proportionally (p constant); removing the upper triangular prism keeps S constant while halving F (p halved).",
        steps_zh=(
            "分析切割后压力 $F$ 与受力面积 $S$ 各自变化",
            "用分割后体积的比例求出剩余块的重量，再与接触面积的比例比较",
            f"判定：{ans}",
        ),
    )


def _jp_u07_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    # water depth from surface h_down = 0.3 m, container height 0.5 m, point 0.2 m above bottom
    h_total = rng.choice([0.5, 0.6])
    h_up = 0.2
    h_depth = round(h_total - h_up, 2)
    p_pa = int(round(1000 * 10 * h_depth))
    if unseen:
        # Inverse solve: given pressure at point A and container total height, find height of A above bottom!
        rho_oil = 800
        h_a_depth = rng.choice([0.3, 0.4])
        h_box = 0.7
        h_above_bot = round(h_box - h_a_depth, 2)
        p_oil = int(round(rho_oil * 10 * h_a_depth))
        return kc_spec(
            stem_zh=f"容器内盛有深 ${h_box}\\text{{ m}}$ 的煤油（$\\rho_\\text{{煤油}} = 0.8\\times 10^3\\text{{ kg/m}}^3$，$g = 10\\text{{ N/kg}}$），测得煤油内部 $B$ 点由液柱产生的压强为 ${p_oil}\\text{{ Pa}}$，则 $B$ 点距离水平容器底面的高度是：",
            stem_en=f"Kerosene ($\\rho=800\\text{{ kg/m}}^3$) is ${h_box}\\text{{ m}}$ deep. Point $B$ has gauge pressure at $g=10$ N/kg of ${p_oil}\\text{{ Pa}}$. Find $B$'s height ABOVE the bottom:",
            correct_zh=f"${h_above_bot:g}\\text{{ m}}$",
            correct_en=f"${h_above_bot:g}\\text{{ m}}$",
            distractors_zh=[
                f"${h_a_depth:g}\\text{{ m}}$",
                f"${h_box:g}\\text{{ m}}$",
                f"${round(h_box - h_a_depth / 1000, 5):g}\\text{{ m}}$",
            ],
            distractors_en=[
                f"${h_a_depth:g}\\text{{ m}}$",
                f"${h_box:g}\\text{{ m}}$",
                f"${round(h_box - h_a_depth / 1000, 5):g}\\text{{ m}}$",
            ],
            misc_codes=(
                "jp_liquid_depth_from_bottom",
                "jp_liquid_pressure_area",
                "jp_density_mass_unit_mix",
            ),
            explanation_zh=f"由 $h_\\text{{深}} = \\frac{{p}}{{\\rho g}} = \\frac{{{p_oil}}}{{800\\times 10}} = {h_a_depth:g}\\text{{ m}}$（距自由液面），故距容器底高度为 ${h_box} - {h_a_depth} = {h_above_bot:g}\\text{{ m}}$。",
            explanation_en=f"Depth from surface is $h = p/(\\rho g) = {h_a_depth}$ m, so height above bottom is ${h_box}-{h_a_depth} = {h_above_bot:g}$ m.",
            steps_zh=(
                f"先算出到自由液面深度 $h = p/(\\rho g) = {h_a_depth:g}\\text{{ m}}$",
                "用总液深减去深度换算为距底高度",
                f"得 ${h_above_bot:g}\\text{{ m}}$",
            ),
        )
    return kc_spec(
        stem_zh=f"容器内盛有深度为 ${h_total}\\text{{ m}}$ 的清水（$\\rho_\\text{{水}} = 1.0\\times 10^3\\text{{ kg/m}}^3$，$g = 10\\text{{ N/kg}}$），水中某点 $A$ 在水平容器底面正上方 ${h_up}\\text{{ m}}$，则 $A$ 点受到水的压强为：",
        stem_en=f"Water is ${h_total}\\text{{ m}}$ deep ($\\rho=1000\\text{{ kg/m}}^3, g=10\\text{{ N/kg}}$). Point $A$ is ${h_up}\\text{{ m}}$ above the bottom. Find gauge pressure at $A$:",
        correct_zh=f"${p_pa}\\text{{ Pa}}$",
        correct_en=f"${p_pa}\\text{{ Pa}}$",
        distractors_zh=[
            f"${int(round(1000 * 10 * h_up))}\\text{{ Pa}}$",
            f"${int(round(1000 * 10 * h_total))}\\text{{ Pa}}$",
            f"${p_pa // 10}\\text{{ Pa}}$",
        ],
        distractors_en=[
            f"${int(round(1000 * 10 * h_up))}\\text{{ Pa}}$",
            f"${int(round(1000 * 10 * h_total))}\\text{{ Pa}}$",
            f"${p_pa // 10}\\text{{ Pa}}$",
        ],
        misc_codes=("jp_liquid_depth_from_bottom", "jp_liquid_pressure_area", "formula_misapplied"),
        explanation_zh=f"液体深度 $h$ 必须是从自由液面向下到研究点的竖直距离：$h = {h_total} - {h_up} = {h_depth}\\text{{ m}}$（切勿错代距底高度 ${h_up}\\text{{ m}}$），故 $p = \\rho gh = {p_pa}\\text{{ Pa}}$。",
        explanation_en=f"Depth is measured downward from the free surface: $h={h_total}-{h_up}={h_depth}$ m, so $p=\\rho gh={p_pa}$ Pa.",
        steps_zh=(
            f"先求从自由液面向下量取的深度 $h = {h_total} - {h_up} = {h_depth}\\text{{ m}}$",
            "代入 $p = \\rho gh$",
            f"算出 ${p_pa}\\text{{ Pa}}$",
        ),
    )


def _jp_u07_t03_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    shape = rng.choice(["上宽下窄的敞口碗形容器", "上窄下宽的锥形瓶容器"])
    is_wide_top = "敞口" in shape
    if unseen:
        # Quantitative cylindrical vs flared vs tapered bottom pressure & force comparison!
        return kc_spec(
            stem_zh="忽略大气压，三个水平底面积 $S$ 相等的容器（甲为直柱形、乙为上宽下窄、丙为上窄下宽），装入相同深度 $h$ 的静水，比较水对容器底部的压强 $p$ 和压力 $F$：",
            stem_en="Neglect atmospheric pressure. Three open containers with equal base $S$ (cylinder A, flared B, tapered C) hold water to the SAME depth $h$. Compare bottom pressure $p$ and force $F$:",
            correct_zh="$p_\\text{甲} = p_\\text{乙} = p_\\text{丙}$，且 $F_\\text{甲} = F_\\text{乙} = F_\\text{丙}$",
            correct_en="$p_A = p_B = p_C$ and $F_A = F_B = F_C$",
            distractors_zh=[
                "$p_\\text{甲} = p_\\text{乙} = p_\\text{丙}$，但装水最多的乙底面压力 $F_\\text{乙}$ 最大",
                "装水最少的丙水深虽相同，底面压强 $p_\\text{丙}$ 最小",
                "在底面处距底的高度为零，因此水在各底面产生的压强都为零",
            ],
            distractors_en=[
                "Equal p but B has largest F",
                "C has smallest p",
                "The liquid pressure is zero at all three bases because the height above each base is zero",
            ],
            misc_codes=(
                "jp_vessel_shape_force_mix",
                "jp_liquid_pressure_area",
                "jp_liquid_depth_from_bottom",
            ),
            explanation_zh="同种液体等深度时由 $p = \\rho gh$ 知底面压强相等；又因底面积 $S$ 相同，由 $F = pS$ 知水对容器底的压力也全部相等（与容器装水总重力无关）。",
            explanation_en="Same liquid and depth gives equal $p = \\rho gh$; equal base $S$ then gives equal bottom force $F = pS$.",
            steps_zh=(
                "先在液面与各自的容器底之间画出竖直的深度线。",
                "由液体密度和深度比较底面所受的液体压强，再检查底面积是否相同。",
                "同种液体等深度时由 $p = \\rho gh$ 知底面压强相等；又因底面积 $S$ 相同，由 $F = pS$ 知水对容器底的压力也全部相等（与容器装水总重力无关）。",
            ),
        )
    ans = (
        "液体对容器底的压力 $F < G_\\text{液}$"
        if is_wide_top
        else "液体对容器底的压力 $F > G_\\text{液}$"
    )
    wrong = (
        "液体对容器底的压力 $F > G_\\text{液}$"
        if is_wide_top
        else "液体对容器底的压力 $F < G_\\text{液}$"
    )
    return kc_spec(
        stem_zh=f"将一定质量的均匀液体装入“{shape}”中，保持液面以下的侧壁逐渐向外张开或向内收窄，容器敞口，静置于水平桌面。比较液体对容器底部的压力 $F$ 与液体自身重力 $G_\\text{{液}}$ 的大小关系（底面水平，忽略大气压）：",
        stem_en=f"A liquid fills a vessel with a flat base and sides that {'flare outward' if is_wide_top else 'taper inward'} upward. Neglect atmospheric pressure. Compare the force $F$ on the bottom to the liquid weight $G$.",
        correct_zh=ans,
        correct_en="$F < G$" if is_wide_top else "$F > G$",
        distractors_zh=[
            wrong,
            "这种形状也可用液重除以底面积求底面压强，故底面压力等于液重",
            "还须知道容器对桌面的压力才能比较",
        ],
        distractors_en=[
            "$F > G$" if is_wide_top else "$F < G$",
            "Dividing the liquid weight by the base area gives the bottom pressure for this shape, so $F=G$",
            "The force on the table is needed before the comparison can be made",
        ],
        misc_codes=(
            "jp_vessel_shape_force_mix",
            "jp_liquid_pressure_area",
            "jp_solid_pressure_area_err",
        ),
        explanation_zh="求液体对非柱形容器底压力应先求压强 $p = \\rho gh$，再求 $F = pS = \\rho ghS$（对应以底面积 $S$ 为底的等高液柱重）：上宽下窄时侧壁分担部分液重故 $F < G$；上窄下宽时 $F > G$。",
        explanation_en="Liquid force on bottom equals the weight of a vertical liquid column of base $S$ and height $h$: $<G$ if flared, $>G$ if tapered upward.",
        steps_zh=(
            "按“先压强 $p=\\rho gh$ 后压力 $F=pS$”顺序比较体积",
            "画出底面向上作竖直柱体对比实际装液量",
            f"判定：{ans}",
        ),
    )


def _jp_u07_t04_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        # Depth increase vs gauge calibration check!
        return kc_spec(
            stem_zh="用微小压强计探究液体内部压强时，发现探头尚在空气中，静置后仍未调平 U 形管（左侧液面略低于右侧），随后要在静水中竖直下移探头，正确的调整方法和下移时的现象分别是：",
            stem_en="Before submerging a U-tube pressure probe deeper, the U-tube meniscus is uneven. What should be done first and what happens as probe goes deeper?",
            correct_zh="先取下软管重新安装使液面相平；下移时高度差增大",
            correct_en="Detach and re-seat tubing to level U-tube; going deeper increases height difference",
            distractors_zh=[
                "将仪器倾斜调到等高，下移时高度差不变",
                "下移时还必须改变液体密度才能探究深度的影响",
                "先让两侧液面相平，下移时只有换成底面积更大的容器，高度差才会增大",
            ],
            distractors_en=[
                "Tilt the gauge until level. The difference stays constant with depth",
                "Change density as well to test the effect of depth",
                "Level the columns first. A deeper reading will increase only in a wider container",
            ],
            misc_codes=(
                "jp_pressure_gauge_u_conn",
                "jp_ctrl_var_uncontrolled",
                "jp_liquid_pressure_area",
            ),
            explanation_zh="使用前 U 形管若不等高说明膜盒内外气压可能不等，应拆下软管重装使其通大气自然平齐；下移深度增大时 $p = \\rho gh$ 增大，高度差变大。",
            explanation_en="Re-seat tubing to equalize internal pressure to atmosphere; increasing depth raises $p = \\rho gh$.",
            steps_zh=(
                "探头尚在空气中，先检查压强计的两端是否都与大气等压。",
                "怎样让软管中的空气与外界重新相通？调平后再根据深度与液体压强的关系判断。",
                "先取下软管重新安装使液面相平；下移时高度差增大",
            ),
        )
    var = rng.choice(
        ["只把金属盒探头在同一深度旋转不同朝向", "保持深度和朝向不变，把清水换成浓盐水"]
    )
    is_dir = "旋转" in var
    ans = "U 形管两侧液面高度差不变" if is_dir else "U 形管两侧液面高度差变大"
    return kc_spec(
        stem_zh=f"用 U 形管微小压强计探究液体内部压强规律时，探头浸在液面下，压强计已调零且气密性良好。实验操作为“{var}”。哪一项描述符合实验条件和测量结果？",
        stem_en="A leak-free U-tube gauge has been zeroed. Rotate its probe at a fixed depth in still water. Which statement fits the setup and the readings?"
        if is_dir
        else "A leak-free U-tube gauge has been zeroed. Replace water with denser brine while keeping probe depth below the surface and orientation fixed. Which statement fits the setup and the readings?",
        correct_zh=ans,
        correct_en="Unchanged level difference" if is_dir else "Larger level difference",
        distractors_zh=[
            "测量中两端都通大气，U 形管两侧液面仍相平",
            "如果同时改变探头朝向和深度，仍能单独判断朝向的影响",
            "换粗一点的杯子装同样深度的水，高度差会明显增大",
        ],
        distractors_en=[
            "Both ends are open to air during measurement, so the two levels stay equal",
            "Changing both depth and orientation isolates the effect of orientation",
            "Using a wider beaker at the same water depth increases the level difference",
        ],
        misc_codes=(
            "jp_pressure_gauge_u_conn",
            "jp_ctrl_var_uncontrolled",
            "jp_liquid_pressure_area",
        ),
        explanation_zh="U 形管压强计左端封闭有橡皮膜并非连通器。在同种液体同一深度处向各个方向压强相等；深度相同时液体密度越大压强越大。",
        explanation_en="Pressure depends only on density and depth, not direction or container width; U-tube gauge is not a classic open communicating vessel.",
        steps_zh=(
            "辨别控制变量法保持了哪两个量不变",
            "根据 $p=\\rho gh$ 与液体内部各向等压规律判断高度差",
            f"结论：{ans}",
        ),
    )


def _jp_u07_t05_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        # Different-density liquids in U-tube or ship lock valve sequence!
        rho_x = rng.choice([0.8, 0.9])
        h_w = rng.choice([16, 20])
        h_x = (
            int(round(h_w / rho_x)) if (h_w * 10) % int(rho_x * 10) == 0 else round(h_w / rho_x, 1)
        )
        return kc_spec(
            stem_zh=f"两端均开口，忽略毛细现象。某 U 形管中先装入适量的水（$\\rho_\\text{{水}}=1.0\\text{{ g/cm}}^3$），再向右侧注入不相溶的某种油（$\\rho_\\text{{油}}={rho_x}\\text{{ g/cm}}^3$），界面仍在右侧直管中。静止时从油水界面的水平面起算，两侧液柱的高度关系为：",
            stem_en=f"Water ($1.0\\text{{ g/cm}}^3$) and immiscible oil (${rho_x}\\text{{ g/cm}}^3$) are at rest in an open U-tube (ignore capillarity). The interface remains in the right arm. Compare their heights above it:",
            correct_zh="油柱表面高于水面，密度小的油柱更长",
            correct_en="Oil surface stands higher than water surface because lower density requires a taller column",
            distractors_zh=[
                "因为是连通器，静止时油面和水面依然相平",
                "水面高于油面，因为水的密度比油更大",
                "不管液面上方气压怎样改变，静止时液面高低关系都不能改变",
            ],
            distractors_en=[
                "Levels are equal because it is a U-tube",
                "Water stands higher",
                "Even different surface gas pressures could never change which surface is higher",
            ],
            misc_codes=(
                "jp_pressure_gauge_u_conn",
                "jp_liquid_pressure_area",
                "domain_boundary_omitted",
            ),
            explanation_zh=r"以油水界面为基准，在连通的静水中取同一水平面，两侧压强相等：$\rho_\text{水} g h_\text{水} = \rho_\text{油} g h_\text{油}$，密度更小的油需要更高液柱。",
            explanation_en="Equal interface pressure $\\rho_w g h_w = \\rho_o g h_o$ makes the less-dense oil column taller.",
            steps_zh=(
                "破除“连通器一定液面相平”误区（限定同种液体）",
                "以不相溶的油水界面为基准列 $\\rho_1 h_1 = \\rho_2 h_2$",
                "密度小的油柱液面更高",
            ),
        )
    ex = rng.choice(["水壶壶嘴与壶身、锅炉水位计", "船闸、地漏存水弯防臭管"])
    return kc_spec(
        stem_zh=f"下列生活与工程设施中（例如“{ex}”），忽略毛细现象，关于连通器原理的工作判据与应用辨析完全正确的是：",
        stem_en=f"For communicating vessels such as {'a kettle and its spout or a boiler gauge' if '水壶' in ex else 'a lock or a drain trap'}, which principle holds when capillarity is negligible?",
        correct_zh="下端连通，液面上方气压相等时，同种均匀液体静止后各部分液面相平",
        correct_en="Equal pressure on the surfaces, connected bottom; same liquid at rest settles to equal surface heights",
        distractors_zh=[
            "只要下端连通，即使两侧气压不同，同种液体静止后两侧液面也一定相平",
            "装不同密度液体静止时液面也必定相平",
            "用吸管喝饮料和高压锅都是利用连通器原理工作的",
        ],
        distractors_en=[
            "Equal levels even under unequal gas pressures",
            "Different densities level equally",
            "Straws and pressure cookers are communicating vessels",
        ],
        misc_codes=(
            "jp_pressure_gauge_u_conn",
            "jp_liquid_pressure_area",
            "jp_atm_exist_suction_err",
        ),
        explanation_zh="同种静止液体下部连通，同一水平面的压强相等。上方气压相等时，液面相平。敞口容器都通大气，锅炉水位计则与锅炉上部气室相通。",
        explanation_en="Equal pressures on top of the same connected liquid at rest give equal levels. A boiler gauge also shares the gas pressure above the water.",
        steps_zh=(
            "检查底部是否连通，液体是否静止。",
            "比较两侧液面上的气压和液柱密度，再从同一水平面的压强关系判断。",
            "下端连通，液面上方气压相等时，同种均匀液体静止后各部分液面相平",
        ),
    )


def _jp_u07_t06_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        # Suction cup force estimation! F = p_0 * S
        area_cm2 = rng.choice([20, 30, 40])
        f_max = int(round(1.0e5 * area_cm2 * 1e-4))
        return kc_spec(
            stem_zh=f"将一吸盘紧压在平整竖直墙面上，假设内部真空且忽略吸盘自重和黏附力（吸盘有效面积 $S = {area_cm2}\\text{{ cm}}^2$，取大气压 $p_0 = 1.0\\times 10^5\\text{{ Pa}}$），则内外压强差产生的最大法向力及吸盘能粘在墙上的根本原因是：",
            stem_en=f"An evacuated suction cup ($S={area_cm2}\\text{{ cm}}^2$, $p_0=1.0\\times 10^5\\text{{ Pa}}$) sticks to a wall. Find atmospheric push force and cause:",
            correct_zh=f"${f_max}\\text{{ N}}$；外界大气压把吸盘压在墙上",
            correct_en=f"${f_max}\\text{{ N}}$; external atmospheric pressure presses it against the wall",
            distractors_zh=[
                f"${f_max * 100}\\text{{ N}}$；将平方厘米换成平方米只需除以一百，外界气压把吸盘压紧",
                f"${f_max}\\text{{ N}}$；吸盘内部产生了主动向墙里抽气的“吸力”",
                f"${area_cm2}\\text{{ N}}$；吸盘受重力与大气压力直接二力平衡",
            ],
            distractors_en=[
                f"${f_max * 100}$ N from dividing the area in square centimetres by one hundred. External air presses the cup in",
                f"${f_max}$ N; internal suction force",
                f"${area_cm2}$ N; gravity balances atmospheric force",
            ],
            misc_codes=(
                "jp_si_area_vol_unit_err",
                "jp_atm_exist_suction_err",
                "jp_inertia_force_miscon",
            ),
            explanation_zh=f"$S = {area_cm2}\\times 10^{{-4}}\\text{{ m}}^2$，压力 $F = p_0 S = 1.0\\times 10^5 \\times {area_cm2 * 1e-4:g} = {f_max}\\text{{ N}}$；此处的“吸附”来自外界大气压强把吸盘紧压在墙面上。",
            explanation_en=f"$F = p_0 S = {f_max}$ N; external air pressure pushes the cup onto the wall.",
            steps_zh=(
                f"换算吸盘面积 ${area_cm2}\\text{{ cm}}^2 = {area_cm2 * 1e-4:g}\\text{{ m}}^2$",
                "用内外压强差乘有效面积。想一想，哪一侧的空气在施力？",
                f"真空侧的气压按零计。外界大气压产生的法向压力为 $p_0 S={f_max}\\text{{ N}}$，方向指向墙面。",
            ),
        )
    phenom = rng.choice(
        ["覆杯实验中杯口密封，倒置后纸片和杯中水都不掉落", "用吸管把敞口杯中的牛奶吸入口中"]
    )
    return kc_spec(
        stem_zh=f"关于“{phenom}”的物理机理及 $1$ 标准大气压数值，下列解释与数值完全正确的是：",
        stem_en=f"Explain {'the card supporting water in an inverted sealed glass' if '纸片' in phenom else 'milk rising in a straw in an open cup'} and state standard atmospheric pressure.",
        correct_zh="这是大气压强作用的结果，$1$ 标准大气压约为 $1.013\\times 10^5\\text{ Pa}$",
        correct_en="Caused by external atmospheric pressure pushing; $1\\text{ atm} \\approx 1.013\\times 10^5\\text{ Pa}$",
        distractors_zh=[
            "外界空气施加压力，标准大气压约为 $101.3\\text{ kPa}$，即 $101.3\\text{ Pa}$",
            "外界空气施加压力，受压面积增大时标准大气压也同比例增大",
            "真空会主动向上拉液体，标准大气压约为 $1.013\\times 10^5\\text{ Pa}$",
        ],
        distractors_en=[
            "Outside air pushes. Standard pressure is about 101.3 kPa, or 101.3 Pa",
            "External air pushes. Standard pressure increases in proportion to the area",
            "Vacuum pulls the liquid upward. Standard pressure is about $1.013\\times 10^5\\text{ Pa}$",
        ],
        misc_codes=(
            "jp_si_area_vol_unit_err",
            "jp_solid_pressure_area_err",
            "jp_atm_exist_suction_err",
        ),
        explanation_zh="覆杯时纸片密封杯口，外侧空气向上的压力能托住纸片和水。用吸管时管内气压降低，杯中液面上方的空气把液体压入管内。两例都要比较内外压强。",
        explanation_en="Atmospheric pressure supports the card under the inverted glass and raises milk when pressure in a straw is reduced.",
        steps_zh=(
            "找出外界空气在哪里施加压力，在图中标明方向。",
            "若两侧压强相同，原来的现象还能保持吗？检查选项中的压强单位和数量级。",
            "外界空气从压强较大的一侧施压。一个标准大气压约为 $1.013\\times10^5\\text{ Pa}$。",
        ),
    )


def _jp_u07_t06_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        # Compare two scenarios that DO change height difference: air leak into top OR climbing high mountain!
        case_t = rng.choice(
            [
                (
                    "把整套托里拆利实验装置从海平面带到海拔 $3000\\text{ m}$ 的高山顶",
                    "水银柱竖直高度差减小",
                ),
                ("实验时不慎在玻璃管顶端混入了少量空气（非真空）", "水银柱竖直高度差减小"),
            ]
        )
        return kc_spec(
            stem_zh=f"模拟托里拆利实验，忽略毛细作用，温度和重力常量近似不变，除描述的变化外其他条件不变（原在海平面测得水银柱高 $760\\text{{ mm}}$），若出现“{case_t[0]}”的情况，则管内外水银面的竖直高度差将：",
            stem_en=f"In a Torricelli simulation starting at 760 mm with fixed temperature and g, negligible capillarity and all other conditions unchanged, {'the apparatus moves to a mountain at 3000 m' if '山' in case_t[0] else 'some air enters the evacuated space'}. What happens to the vertical column height?",
            correct_zh=case_t[1],
            correct_en="Vertical column height decreases",
            distractors_zh=[
                "水银柱竖直高度差保持 $760\\text{ mm}$ 不变",
                "水银柱竖直高度差增大",
                "管内水银立刻全部掉入水银槽，高度差降为 $0\\text{ mm}$",
            ],
            distractors_en=[
                "Vertical column height remains 760 mm",
                "Vertical column height increases",
                "All mercury drains and the height drops to 0 mm",
            ],
            misc_codes=(
                "jp_atm_torricelli_tilt_err",
                "jp_atm_exist_suction_err",
                "jp_pressure_gauge_u_conn",
            ),
            explanation_zh="由 $p_\\text{外} = p_\\text{顶部气} + \\rho_{\\text{Hg}}gh$ 可知：上高山时外界气压 $p_\\text{外}$ 减小，或管顶混入空气使 $p_\\text{顶部气} > 0$，都会导致水银柱竖直高度 $h$ 减小。",
            explanation_en="From $p_\\text{atm} = p_\\text{top} + \\rho g h$, lower ambient $p_\\text{atm}$ or trapped air $p_\\text{top} > 0$ reduces column height $h$.",
            steps_zh=(
                "写出等压平衡式 $p_\\text{外} = p_\\text{顶} + \\rho_{\\text{Hg}}gh$",
                "判断外部气压减小或管顶漏气的影响",
                "得出竖直高度差减小",
            ),
        )
    op = rng.choice(
        [
            "将玻璃管略微倾斜（管口仍在水银槽液面下）",
            "换用更粗一些的玻璃管",
            "将玻璃管略微向上提一些（管口未离开水银面）",
        ]
    )
    return kc_spec(
        stem_zh=f"模拟托里拆利实验，外界气压和温度不变，管足够长，忽略毛细现象（测得水银柱竖直高度差为 $760\\text{{ mm}}$ ）。若保持管顶仍为真空而执行“{op}”，则管内外水银面的竖直高度差将：",
        stem_en=f"Simulate a 760 mm Torricelli column at fixed temperature and pressure, with vacuum at the top and negligible capillarity. What happens to the height difference if a sufficiently long tube is {'tilted a little' if '倾斜' in op else 'replaced by a wider one' if '粗' in op else 'raised slightly without removing its end from the liquid'}?",
        correct_zh="保持 $760\\text{ mm}$ 不变",
        correct_en="Remains $760\\text{ mm}$",
        distractors_zh=[
            "竖直高度差会变大",
            "竖直高度差会变小",
            "管内水银会迅速下降，最终与槽内水银面完全相平",
        ],
        distractors_en=[
            "Vertical column height increases",
            "Decreases",
            "Drops flush to reservoir",
        ],
        misc_codes=(
            "jp_atm_torricelli_tilt_err",
            "jp_liquid_depth_from_bottom",
            "jp_pressure_gauge_u_conn",
        ),
        explanation_zh="由 $p_0 = \\rho_{\\text{水银}}gh$ 可知，水银柱竖直高度 $h$ 在同一地点只取决于外部大气压 $p_0$ 与液体密度，与玻璃管粗细、倾斜角度、上提/下压深度均无关。",
        explanation_en="Since $p_0 = \\rho g h$, vertical column height $h$ is independent of tube tilt, diameter, or submergence depth.",
        steps_zh=(
            "水银静止后，在管内找到与槽内自由液面等高的位置，比较两处压强。",
            "公式 $p_0=\\rho g h$ 中的 $h$ 是沿管的长度还是竖直高度差？检查操作改变了哪些量。",
            "判定在题设条件下，竖直高度差 $760\\text{ mm}$ 不变",
        ),
    )


def _jp_u07_t07_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        case_b = rng.choice(
            [
                (
                    "高铁气流的简化模型中，测得模型人偶靠车的一侧气流比外侧快且静压较低",
                    "这个瞬间两侧压力的合力指向列车",
                ),
                (
                    "风洞实测机翼上方平均流速较大、平均静压低于下方",
                    "上下表面压力差使机翼受到向上的升力",
                ),
            ]
        )
        is_train = "高铁" in case_b[0]
        return kc_spec(
            stem_zh=f"应用“流体压强与流速关系”解释工程现象「{case_b[0]}」，按两侧有效面积相同估算，哪项结论有观测支持：",
            stem_en="A train model has faster air and lower static pressure on the train side of a dummy. What follows for equal effective areas?"
            if is_train
            else "Air above a wind-tunnel wing is faster and at lower mean pressure than below. What follows for equal projected areas?",
            correct_zh=case_b[1],
            correct_en="The net pressure force is toward the train"
            if is_train
            else "The pressure difference contributes upward lift",
            distractors_zh=[
                "流速大的一侧静压更大，于是物体受到指向流速较小一侧的压力合力",
                "低压侧会主动吸引物体，合力完全不取决于两侧的压力差",
                "两侧面积相同，因此无论静压相差多少，压力都会相互抵消",
            ],
            distractors_en=[
                "Faster flow has higher pressure",
                "Suction pulls independently of the pressure difference",
                "Equal areas make the forces cancel for any pressure difference",
            ],
            misc_codes=(
                "jp_bernoulli_flow_p_invert",
                "jp_atm_exist_suction_err",
                "jp_solid_pressure_area_err",
            ),
            explanation_zh="根据实测静压比较两侧压力。人偶外侧压力较大，合力指向车侧。机翼下方压力较大，合力向上。真实列车周围的气流随位置和时刻变化，机翼上下的气流也不必同时到达后缘。",
            explanation_en="Compare measured pressures. The net push is toward the train or upward on the wing. Real flows vary, and air parcels need not meet again at the trailing edge.",
            steps_zh=(
                "根据实测数据找出两侧静压的高低，标出两侧压力的方向。",
                "有效面积相同，比较压力大小。两侧压力能否相互抵消？",
                case_b[1],
            ),
        )
    scene = rng.choice(
        ["向两张自然下垂的白纸中间吹气", "用倒置漏斗演示乒乓球悬停，稳定气流经过球和漏斗之间的窄缝"]
    )
    ans = (
        "外侧较高的气压使两张纸向中间靠拢"
        if "白纸" in scene
        else "球上方较低的静压使上下压力差能够托住球"
    )
    return kc_spec(
        stem_zh=f"流体压强与流速实验：若按规范进行“{scene}”，测得窄缝内的静压较低，忽略其他气流扰动。哪项与观察相符：",
        stem_en="Blow between two hanging sheets. Measured pressure between them falls. What happens?"
        if "白纸" in scene
        else "A steady jet through an inverted funnel reduces pressure in the gap above a suspended ball. What supports it?",
        correct_zh=ans,
        correct_en="Papers move together under the higher outside pressure"
        if "白纸" in scene
        else "The pressure difference can support the ball",
        distractors_zh=[
            "缝内流速快，静压反而较高，把纸推开"
            if "白纸" in scene
            else "窄缝流速快，静压反而较高，把球向下推",
            "低压区主动把物体吸过去，外侧或下方的空气压力不起作用",
            "若两面投影面积相同，即使两面静压不同，气体压力也必定相互抵消",
        ],
        distractors_en=[
            "High pressure in the fast gap flow pushes the papers apart"
            if "白纸" in scene
            else "High pressure in the fast gap flow pushes the ball down",
            "The gap alone pulls, independent of the pressure on the other side",
            "Equal projected areas give equal forces even under different pressures",
        ],
        misc_codes=(
            "jp_bernoulli_flow_p_invert",
            "jp_atm_exist_suction_err",
            "jp_solid_pressure_area_err",
        ),
        explanation_zh="在这个装置中，缝隙处流速较大、静压较小，外侧或下方的较大气压把纸或球压向低压高速区。",
        explanation_en="Here the fast flow in the gap has lower measured static pressure, creating a net push from slower high-pressure ambient air.",
        steps_zh=(
            "先在物体两侧标出气流方向，找出给定的流速和静压条件。",
            "在图上标出空气压向物体的方向。考虑形状和位置，哪一侧的压力作用更强？",
            ans,
        ),
    )


def _jp_u07_t08_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    G = rng.choice([5, 6, 9])
    F_show = rng.choice([3.2, 4.0])
    if not 0 < F_show < G:
        raise ValueError("Immersion must reduce tension while keeping the string taut")
    f_buoy = round(G - F_show, 2)
    if unseen:
        return kc_spec(
            stem_zh=f"同一桶水密度均匀，石块不吸水、不变形。石块重 $G = {G}\\text{{ N}}$，挂在弹簧测力计下完全浸没在深水桶中 $20\\text{{ cm}}$ 深处时受到浮力为 ${f_buoy:g}\\text{{ N}}$。若再将它缓慢下移到 $50\\text{{ cm}}$ 深处（仍未触底，静止后读数），此时测力计示数应为：",
            stem_en=f"With uniform water and a rigid, nonabsorbing stone, the ${G}\\text{{ N}}$ stone fully submerged at $20\\text{{ cm}}$ experiences ${f_buoy:g}\\text{{ N}}$ buoyancy. Lowered to $50\\text{{ cm}}$ (off bottom and at rest), the scale reads:",
            correct_zh=f"${F_show:g}\\text{{ N}}$",
            correct_en=f"${F_show:g}\\text{{ N}}$",
            distractors_zh=[
                f"${f_buoy:g}\\text{{ N}}$",
                f"${round(max(0.5, F_show - 1.0), 2):g}\\text{{ N}}$",
                f"${G}\\text{{ N}}$",
            ],
            distractors_en=[
                f"${f_buoy:g}\\text{{ N}}$",
                f"${round(max(0.5, F_show - 1.0), 2):g}\\text{{ N}}$",
                f"${G}\\text{{ N}}$",
            ],
            misc_codes=(
                "jp_buoyancy_weighing_swap",
                "jp_buoyancy_depth_increase",
                "jp_buoyancy_sink_bottom_zero",
            ),
            explanation_zh=f"完全浸没后 $V_\\text{{排}} = V_\\text{{物}}$ 不随深度改变，故浮力仍为 ${f_buoy:g}\\text{{ N}}$，弹簧测力计示数 $F_\\text{{示}} = G - F_\\text{{浮}} = {G} - {f_buoy:g} = {F_show:g}\\text{{ N}}$。",
            explanation_en=f"Once submerged, $V_\\text{{disp}}$ and $F_b = {f_buoy:g}$ N stay constant with depth, so $F = G - F_b = {F_show:g}$ N.",
            steps_zh=(
                "判断已完全浸没时 $V_\\text{排}$ 不随深度变化",
                f"确定浮力仍为 ${f_buoy:g}\\text{{ N}}$",
                f"算出测力计示数 $G - F_\\text{{浮}} = {F_show:g}\\text{{ N}}$",
            ),
        )
    return kc_spec(
        stem_zh=f"在“称重法测浮力”实验中，两次均悬挂静止且不接触容器，忽略空气浮力。弹簧测力计在空气中挂某金属块示数 $G = {G}\\text{{ N}}$；将它完全浸没在水中后，弹簧测力计示数变为 $F_\\text{{示}} = {F_show}\\text{{ N}}$。此时金属块受到的浮力 $F_\\text{{浮}}$ 为：",
        stem_en=f"A freely suspended stationary block weighs $G={G}\\text{{ N}}$ in air and reads $F={F_show}\\text{{ N}}$ when submerged in water. Find the buoyant force:",
        correct_zh=f"${f_buoy:g}\\text{{ N}}$",
        correct_en=f"${f_buoy:g}\\text{{ N}}$",
        distractors_zh=[
            f"${F_show:g}\\text{{ N}}$",
            f"${round(G + F_show, 2):g}\\text{{ N}}$",
            "$0\\text{ N}$",
        ],
        distractors_en=[
            f"${F_show:g}\\text{{ N}}$",
            f"${round(G + F_show, 2):g}\\text{{ N}}$",
            "0 N",
        ],
        misc_codes=(
            "jp_buoyancy_weighing_swap",
            "jp_inertia_force_miscon",
            "jp_buoyancy_sink_bottom_zero",
        ),
        explanation_zh=f"由受力平衡 $F_\\text{{浮}} + F_\\text{{示}} = G$ 得称重法公式 $F_\\text{{浮}} = G - F_\\text{{示}} = {G} - {F_show} = {f_buoy:g}\\text{{ N}}$。注意测力计示数不是浮力本身，而是拉力。",
        explanation_en=f"Weighing method: $F_b = G - F_\\text{{reading}} = {G} - {F_show} = {f_buoy:g}$ N.",
        steps_zh=(
            "画受力图：$G$ 向下，$F_\\text{拉}$ 与 $F_\\text{浮}$ 向上",
            f"代入 $F_\\text{{浮}} = G - F_\\text{{示}} = {G} - {F_show}$",
            f"得 ${f_buoy:g}\\text{{ N}}$",
        ),
    )


def _jp_u07_t09_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    v_obj = rng.choice([500, 800])
    v_disp = v_obj // 2
    f_buoy = round(1000 * 10 * v_disp * 1e-6, 2)
    f_wrong = round(1000 * 10 * v_obj * 1e-6, 2)
    if unseen:
        v_tot = rng.choice([400, 800])
        v_sub = v_tot * 3 // 4
        f_alc = round(800 * 10 * v_sub * 1e-6, 2)
        return kc_spec(
            stem_zh=f"一体积为 ${v_tot}\\text{{ cm}}^3$ 的物体在酒精中漂浮，重 ${f_alc:g}\\text{{ N}}$。取酒精密度 $0.8\\times10^3\\text{{ kg/m}}^3$，$g=10\\text{{ N/kg}}$。它露出液面的体积和浮力各是多少？",
            stem_en=f"A ${v_tot}$ cubic centimetre object weighs ${f_alc:g}$ N and floats in alcohol of density 800 kg/m³. At $g=10$ N/kg, find the volume ABOVE the surface and the buoyant force.",
            correct_zh=f"$V_\\text{{露}} = {v_tot - v_sub}\\text{{ cm}}^3$，$F_\\text{{浮}} = {f_alc:g}\\text{{ N}}$",
            correct_en=f"$V_\\text{{exposed}} = {v_tot - v_sub}\\text{{ cm}}^3,\\ F_b = {f_alc:g}\\text{{ N}}$",
            distractors_zh=[
                f"$V_\\text{{露}} = {v_sub}\\text{{ cm}}^3$，$F_\\text{{浮}} = {f_alc:g}\\text{{ N}}$",
                f"$V_\\text{{露}} = {v_tot - v_sub}\\text{{ cm}}^3$，$F_\\text{{浮}} = {round(800 * 10 * v_tot * 1e-6, 2):g}\\text{{ N}}$",
                f"$V_\\text{{露}} = {v_tot // 2}\\text{{ cm}}^3$，$F_\\text{{浮}} = {v_tot * 0.004:g}\\text{{ N}}$",
            ],
            distractors_en=[
                f"$V_\\text{{exposed}}={v_sub}\\text{{ cm}}^3$, $F_b={f_alc:g}$ N",
                f"$V_\\text{{exposed}}={v_tot - v_sub}\\text{{ cm}}^3$, $F_b={round(800 * 10 * v_tot * 1e-6, 2):g}$ N",
                f"$V_\\text{{exposed}}={v_tot // 2}\\text{{ cm}}^3$, $F_b={v_tot * 0.004:g}$ N",
            ],
            misc_codes=("jp_buoyancy_v_disp_mix", "jp_inertia_force_miscon", "formula_misapplied"),
            explanation_zh=f"漂浮时浮力等于重力 ${f_alc:g}\\text{{ N}}$。由浮力除以酒精密度和 $g$ 的乘积，得到浸入体积 ${v_sub}\\text{{ cm}}^3$。露出部分为 ${v_tot}-{v_sub}={v_tot - v_sub}\\text{{ cm}}^3$。",
            explanation_en=f"Floating gives $F_b={f_alc:g}$ N, thus $V_{{sub}}=F_b/(800\\times10)={v_sub * 1e-6:g}$ m³. Subtract the submerged volume to get ${v_tot - v_sub}$ cm³ exposed.",
            steps_zh=(
                "先在漂浮状态下列二力平衡",
                "根据排开酒精的重量算出浸入体积",
                f"$V_\\text{{露}} = {v_tot - v_sub}\\text{{ cm}}^3$，$F_\\text{{浮}} = {f_alc:g}\\text{{ N}}$",
            ),
        )
    return kc_spec(
        stem_zh=f"一体积为 $V_\\text{{物}} = {v_obj}\\text{{ cm}}^3$ 的木块漂浮在水面上，此时有一半体积露出水面（取 $\\rho_\\text{{水}} = 1.0\\times 10^3\\text{{ kg/m}}^3, g = 10\\text{{ N/kg}}$）。则木块排开水的体积与所受浮力分别是：",
        stem_en=f"A ${v_obj}\\text{{ cm}}^3$ block floats with half its volume above water. Take $\\rho=1000\\text{{ kg/m}}^3$ and $g=10\\text{{ N/kg}}$. Find $V_\\text{{disp}}$ and buoyant force:",
        correct_zh=f"$V_\\text{{排}} = {v_disp}\\text{{ cm}}^3$，$F_\\text{{浮}} = {f_buoy:g}\\text{{ N}}$",
        correct_en=f"$V_\\text{{disp}} = {v_disp}\\text{{ cm}}^3, F_b = {f_buoy:g}\\text{{ N}}$",
        distractors_zh=[
            f"$V_\\text{{排}} = {v_obj}\\text{{ cm}}^3$，$F_\\text{{浮}} = {f_wrong:g}\\text{{ N}}$",
            f"$V_\\text{{排}} = {v_disp * 1000}\\text{{ cm}}^3$，$F_\\text{{浮}} = {f_buoy * 1000:g}\\text{{ N}}$",
            f"$V_\\text{{排}} = {v_obj // 4}\\text{{ cm}}^3$，$F_\\text{{浮}} = {f_buoy / 2:g}\\text{{ N}}$",
        ],
        distractors_en=[
            f"$V_\\text{{disp}}={v_obj}\\text{{ cm}}^3$, $F_b={f_wrong:g}$ N",
            f"$V_\\text{{disp}}={v_disp * 1000}\\text{{ cm}}^3$, $F_b={f_buoy * 1000:g}$ N",
            f"$V_\\text{{disp}}={v_obj // 4}\\text{{ cm}}^3$, $F_b={f_buoy / 2:g}$ N",
        ],
        misc_codes=("jp_buoyancy_v_disp_mix", "jp_si_area_vol_unit_err", "formula_misapplied"),
        explanation_zh=f"“一半露出水面”说明浸入水中的 $V_\\text{{排}} = {v_disp}\\text{{ cm}}^3 = {v_disp * 1e-6:g}\\text{{ m}}^3$（非物体总体积 $V_\\text{{物}}$），故 $F_\\text{{浮}} = \\rho_\\text{{水}} g V_\\text{{排}} = {f_buoy:g}\\text{{ N}}$。",
        explanation_en=f"Half exposed means $V_\\text{{disp}} = {v_disp}\\text{{ cm}}^3 = {v_disp * 1e-6:g}\\text{{ m}}^3$, so $F_b = \\rho g V_\\text{{disp}} = {f_buoy:g}$ N.",
        steps_zh=(
            "区分总体积、露出水面的体积和排开水的体积。",
            "将排水体积由立方厘米换为立方米后，用 $F_\\text{浮}=\\rho_\\text{水}g V_\\text{排}$ 计算。",
            f"$V_\\text{{排}} = {v_disp}\\text{{ cm}}^3$，$F_\\text{{浮}} = {f_buoy:g}\\text{{ N}}$",
        ),
    )


def _jp_u07_t10_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    rho_obj = rng.choice([0.6, 0.8])
    rho_liq = rng.choice([1.0, 1.2])
    if unseen:
        return kc_spec(
            stem_zh="将一只重 $0.55\\text{ N}$ 的鸡蛋放入清水中，鸡蛋完全浸没并压在杯底，水能到达下方，忽略接触面积及鸡蛋质量和体积的变化；随后向杯中不断加盐并搅拌，直到鸡蛋恰好悬浮在盐水中，继续加盐后鸡蛋最终漂浮在液面上。每次都待液体均匀且静止后比较。关于三个状态中鸡蛋所受浮力的比较正确的是：",
            stem_en="An egg ($G=0.55\\text{ N}$) rests fully submerged on the bottom with water underneath, then suspends and finally floats as salt is added. Compare the three static states with unchanged egg mass and volume:",
            correct_zh="$F_\\text{沉底} < F_\\text{悬浮} = F_\\text{漂浮} = 0.55\\text{ N}$",
            correct_en="$F_\\text{sink} < F_\\text{suspend} = F_\\text{float} = 0.55\\text{ N}$",
            distractors_zh=[
                "$F_\\text{沉底} < F_\\text{悬浮} < F_\\text{漂浮}$",
                "$F_\\text{沉底} = F_\\text{悬浮} = F_\\text{漂浮} = 0.55\\text{ N}$",
                "$F_\\text{沉底} < F_\\text{漂浮} < F_\\text{悬浮}$",
            ],
            distractors_en=[
                "$F_\\text{sink} < F_\\text{suspend} < F_\\text{float}$",
                "All equal $0.55$ N",
                "$F_\\text{sink} < F_\\text{float} < F_\\text{suspend}$",
            ],
            misc_codes=(
                "jp_buoyancy_v_disp_mix",
                "jp_buoyancy_sink_bottom_zero",
                "jp_float_sink_density_err",
            ),
            explanation_zh="沉底时 $F_\\text{浮} < G$；悬浮和漂浮均为二力平衡态，均满足 $F_\\text{浮} = G = 0.55\\text{ N}$，虽然漂浮时 $V_\\text{排}$ 减小但盐水密度增大使乘积不变。",
            explanation_en="At rest on the bottom, $F_b < G$; both suspension and floating balance weight ($F_b = G = 0.55$ N).",
            steps_zh=(
                "给三种状态分别画出受力图，确定是否有容器底的支持力。",
                "静止时各个向上的力合计都要平衡重力。哪些状态完全靠浮力平衡重力？",
                "$F_\\text{沉底} < F_\\text{悬浮} = F_\\text{漂浮} = 0.55\\text{ N}$",
            ),
        )
    return kc_spec(
        stem_zh=f"将一均质不吸水实心块（密度 ${rho_obj}\\times 10^3\\text{{ kg/m}}^3$）按压浸没在密度为 ${rho_liq}\\times 10^3\\text{{ kg/m}}^3$ 的足量均匀液体中，在不接触容器处从静止释放，忽略吸水和空气浮力，关于松手瞬间及静止最终状态判定正确的是：",
        stem_en=f"A solid block ($\\rho={rho_obj}\\times 10^3\\text{{ kg/m}}^3$) is released from rest fully submerged away from boundaries in a uniform liquid ($\\rho={rho_liq}\\times 10^3\\text{{ kg/m}}^3$). Predict motion and final state:",
        correct_zh="松手瞬间 $F_\\text{浮} > G$ 故上浮，最终漂浮在液面上",
        correct_en="$F_b > G$ at release so it rises and finally floats ($F_b' = G$)",
        distractors_zh=[
            "因为 $\\rho_\\text{物} < \\rho_\\text{液}$，所以它悬浮在液体中",
            "因为一直受浮力，最终沉底时浮力等于重力",
            "上浮过程中越靠近水面浮力越大，露出液面后浮力仍不变",
        ],
        distractors_en=[
            "Suspends inside liquid",
            "Sinks to bottom",
            "Buoyant force increases while rising submerged",
        ],
        misc_codes=(
            "jp_float_sink_density_err",
            "jp_buoyancy_sink_bottom_zero",
            "jp_buoyancy_v_disp_mix",
        ),
        explanation_zh=f"比较密度（单位均为千克每立方米），${rho_obj}\\times10^3 < {rho_liq}\\times10^3$，浸没时 $F_\\text{{浮}} > G$ 必上浮；露出液面 $V_\\text{{排}}$ 减小直到 $F_\\text{{浮}}' = G$ 静止漂浮（悬浮需 $\\rho_\\text{{物}} = \\rho_\\text{{液}}$）。",
        explanation_en="Solid object with $\\rho_\\text{obj} < \\rho_\\text{liq}$ rises and floats; suspension requires equal densities.",
        steps_zh=(
            "比较物体与液体的密度，先按完全浸没的体积计算排液的质量。",
            "由刚释放时的合力方向判断运动趋势，再检查露出液面后排液体积怎样变化。",
            "松手瞬间 $F_\\text{浮} > G$ 故上浮，最终漂浮在液面上",
        ),
    )


def _jp_u07_t10_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    G = rng.choice([10, 12])
    rho_ratio = rng.choice([2.5, 4.0])
    f_b = G / rho_ratio
    f_n = G - f_b
    if unseen:
        return kc_spec(
            stem_zh=f"一重为 $G = {G}\\text{{ N}}$ 的实心金属块在盛水容器底部完全浸没并静止（底面有水进入，接触面积可忽略），测得杯底对金属块的支持力 $F_N = {f_n:g}\\text{{ N}}$（取 $\\rho_\\text{{水}} = 1.0\\times 10^3\\text{{ kg/m}}^3$）。该金属块的密度为：",
            stem_en=f"A fully submerged solid block with water underneath (water density 1000 kg/m³) ($G={G}\\text{{ N}}$) rests on the bottom of a water tank with normal force $F_N={f_n:g}\\text{{ N}}$. Find its density:",
            correct_zh=f"${rho_ratio:g}\\times 10^3\\text{{ kg/m}}^3$",
            correct_en=f"${rho_ratio:g}\\times 10^3\\text{{ kg/m}}^3$",
            distractors_zh=[
                f"${G / f_n:.2f}\\times 10^3\\text{{ kg/m}}^3$",
                f"${rho_ratio * 1000:g}\\times 10^3\\text{{ kg/m}}^3$",
                "$1.0\\times 10^3\\text{ kg/m}^3$",
            ],
            distractors_en=[
                f"${G / f_n:.2f}\\times 10^3\\text{{ kg/m}}^3$",
                f"${rho_ratio * 1000:g}\\times 10^3\\text{{ kg/m}}^3$",
                "$1.0\\times 10^3\\text{ kg/m}^3$",
            ],
            misc_codes=(
                "jp_buoyancy_weighing_swap",
                "jp_density_mass_unit_mix",
                "jp_buoyancy_sink_bottom_zero",
            ),
            explanation_zh=f"沉底受三力平衡：$F_\\text{{浮}} = G - F_N = {G} - {f_n:g} = {f_b:g}\\text{{ N}}$；因全浸没 $V_\\text{{物}} = V_\\text{{排}}$，故 $\\rho_\\text{{物}} = \\frac{{G}}{{F_\\text{{浮}}}}\\rho_\\text{{水}} = \\frac{{{G}}}{{{f_b:g}}}\\times 1.0\\times 10^3 = {rho_ratio:g}\\times 10^3\\text{{ kg/m}}^3$。",
            explanation_en=f"$F_b = G - F_N = {f_b:g}$ N, and $\\rho_\\text{{obj}} = (G/F_b)\\rho_w = {rho_ratio:g}\\times 10^3\\text{{ kg/m}}^3$.",
            steps_zh=(
                f"由三力平衡算出 $F_\\text{{浮}} = G - F_N = {f_b:g}\\text{{ N}}$",
                "利用全浸没 $V_\\text{物} = V_\\text{排}$ 得 $\\rho_\\text{物}/\\rho_\\text{水} = G/F_\\text{浮}$",
                f"求出 ${rho_ratio:g}\\times 10^3\\text{{ kg/m}}^3$",
            ),
        )
    return kc_spec(
        stem_zh=f"一重为 $G = {G}\\text{{ N}}$ 的实心金属块（密度是水的 ${rho_ratio:g}$ 倍）在水槽底部完全浸没并静止（水能到达下表面，接触面积可忽略），此时它受到的水的浮力 $F_\\text{{浮}}$ 与槽底对它的支持力 $F_N$ 分别为：",
        stem_en=f"A solid metal block ($G={G}\\text{{ N}}$, density ${rho_ratio:g}\\times$ water) rests fully submerged at the bottom with water underneath. Find $F_b$ and bottom normal force $F_N$:",
        correct_zh=f"$F_\\text{{浮}} = {f_b:g}\\text{{ N}}$，$F_N = {f_n:g}\\text{{ N}}$",
        correct_en=f"$F_b = {f_b:g}\\text{{ N}},\\ F_N = {f_n:g}\\text{{ N}}$",
        distractors_zh=[
            f"$F_\\text{{浮}} = {G}\\text{{ N}}$，$F_N = 0\\text{{ N}}$",
            f"$F_\\text{{浮}} = 0\\text{{ N}}$，$F_N = {G}\\text{{ N}}$",
            f"$F_\\text{{浮}} = {f_n:g}\\text{{ N}}$，$F_N = {f_b:g}\\text{{ N}}$",
        ],
        distractors_en=[
            f"$F_b={G}$ N, $F_N=0$ N",
            f"$F_b=0$ N, $F_N={G}$ N",
            f"$F_b={f_n:g}$ N, $F_N={f_b:g}$ N",
        ],
        misc_codes=(
            "jp_float_sink_density_err",
            "jp_buoyancy_sink_bottom_zero",
            "jp_buoyancy_weighing_swap",
        ),
        explanation_zh=f"沉底物体完全浸没，$V_\\text{{排}} = V_\\text{{物}}$，故 $F_\\text{{浮}} = \\frac{{\\rho_\\text{{水}}}}{{\\rho_\\text{{物}}}}G = {f_b:g}\\text{{ N}}$；由三力平衡 $F_\\text{{浮}} + F_N = G$ 得支持力 $F_N = {f_n:g}\\text{{ N}}$（水能到达下表面是这里使用排水体积计算浮力的前提）。",
        explanation_en=f"Submerged on bottom: $F_b = G/(\\rho_\\text{{obj}}/\\rho_\\text{{w}}) = {f_b:g}$ N, and $F_N = G - F_b = {f_n:g}$ N.",
        steps_zh=(
            "确认下表面有水且接触面积可忽略",
            "由密度比求浸没时排开水的重力，再列物体在竖直方向的平衡方程。",
            f"$F_\\text{{浮}} = {f_b:g}\\text{{ N}}$，$F_N = {f_n:g}\\text{{ N}}$",
        ),
    )


def _jp_u07_t11_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        h_w = rng.choice([12, 15])
        rho_x = rng.choice([0.8, 1.2])
        h_x = round(h_w / rho_x, 2)
        return kc_spec(
            stem_zh=f"一支自制等截面直柱形密度计竖直漂浮在纯水中（$\\rho_\\text{{水}} = 1.0\\text{{ g/cm}}^3$）时，浸入水中的长度为 ${h_w}\\text{{ cm}}$。将它擦干后放入密度为 ${rho_x}\\text{{ g/cm}}^3$ 的另一种液体中仍竖直漂浮，则它浸入该液体中的深度应为：",
            stem_en=f"A cylindrical hydrometer submerges ${h_w}\\text{{ cm}}$ in water ($1.0\\text{{ g/cm}}^3$). How deep does it submerge in a ${rho_x}\\text{{ g/cm}}^3$ liquid?",
            correct_zh=f"${h_x:g}\\text{{ cm}}$",
            correct_en=f"${h_x:g}\\text{{ cm}}$",
            distractors_zh=[
                f"${round(h_w * rho_x, 1):g}\\text{{ cm}}$",
                f"${h_w}\\text{{ cm}}$",
                f"${round(h_x * 10, 1):g}\\text{{ cm}}$",
            ],
            distractors_en=[
                f"${round(h_w * rho_x, 1):g}\\text{{ cm}}$",
                f"${h_w}\\text{{ cm}}$",
                f"${round(h_x * 10, 1):g}\\text{{ cm}}$",
            ],
            misc_codes=(
                "jp_hydrometer_scale_dir_err",
                "jp_buoyancy_v_disp_mix",
                "jp_si_area_vol_unit_err",
            ),
            explanation_zh=f"同一支密度计始终漂浮，故 $F_\\text{{浮}} = G$ 不变，即 $\\rho_\\text{{水}} g S h_\\text{{水}} = \\rho_\\text{{液}} g S h_\\text{{液}}$，解得 $h_\\text{{液}} = \\frac{{1.0\\times {h_w}}}{{{rho_x}}} = {h_x:g}\\text{{ cm}}$。",
            explanation_en=f"Constant $F_b=G$ gives $\\rho_w h_w = \\rho_x h_x$, so $h_x = {h_w}/{rho_x} = {h_x:g}$ cm.",
            steps_zh=(
                "由两次均漂浮列 $F_\\text{浮1} = F_\\text{浮2}$",
                "约去 $g S$ 得反比关系 $\\rho_1 h_1 = \\rho_2 h_2$",
                f"算得 $h_\\text{{液}} = {h_x:g}\\text{{ cm}}$",
            ),
        )
    liq = rng.choice(["浓盐水（密度大于纯水）", "酒精（密度小于纯水）"])
    is_salt = "盐" in liq
    ans = (
        "在浓盐水中受到的浮力不变，浸入深度变浅，刻度上小下大、上疏下密"
        if is_salt
        else "在酒精中受到的浮力不变，浸入深度变深，刻度上小下大、上疏下密"
    )
    return kc_spec(
        stem_zh=f"同一支等截面柱形密度计先放入纯水中漂浮，再放入“{liq}”中仍竖直漂浮。对比两次状态，密度计所受浮力与刻度分布规律分别是：",
        stem_en=f"The same cylindrical hydrometer floats in water and then in {'denser brine' if is_salt else 'less dense alcohol'}. Compare buoyancy and scale marks.",
        correct_zh=ans,
        correct_en=f"Constant buoyancy, {'less' if is_salt else 'more'} of the rod submerged. Density labels increase downward and get closer together",
        distractors_zh=[
            "在第二种液体中受到的浮力变大，刻度是上大下小均匀分布",
            "在第二种液体中受到的浮力变小，刻度是均匀分布的",
            "两液体中浸入深度相同，上端密度刻度较大",
        ],
        distractors_en=[
            "Buoyant force larger in the second liquid, equally spaced marks increasing upward",
            "Buoyant force smaller in the second liquid, equally spaced marks",
            "Same depth; larger density at top",
        ],
        misc_codes=(
            "jp_hydrometer_scale_dir_err",
            "jp_float_sink_density_err",
            "jp_buoyancy_v_disp_mix",
        ),
        explanation_zh="同一支密度计始终漂浮，故 $F_\\text{浮} = G$ 恒定不变。由 $G = \\rho_\\text{液} g S h_\\text{浸}$ 得 $h_\\text{浸} = \\frac{G}{\\rho_\\text{液}gS}$（与 $\\rho$ 成反比）：密度越大浸入越浅，故刻度“上小下大”且上疏下密不均匀。",
        explanation_en="Floating means $F_b = G$ is constant, so submerged depth $h \\propto 1/\\rho$: readings increase downward non-uniformly.",
        steps_zh=(
            "同一支密度计在两种液体中均竖直漂浮。比较两次排开液体的质量。",
            "从密度计底端向上量浸入长度。液体密度改变时，液面与哪一条刻度对齐？",
            "同一支密度计始终漂浮，故 $F_\\text{浮} = G$ 恒定不变。由 $G = \\rho_\\text{液} g S h_\\text{浸}$ 得 $h_\\text{浸} = \\frac{G}{\\rho_\\text{液}gS}$（与 $\\rho$ 成反比）：密度越大浸入越浅，故刻度“上小下大”且上疏下密不均匀。",
        ),
    )


def _jp_u07_t12_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        boat_case = rng.choice(
            [
                (
                    "小船载着一块大铁块漂浮在游泳池中，若把铁块从船上抛入水中（铁块沉入池底，底面与水接触）",
                    "池中水面下降",
                ),
                (
                    "小船载着一根实心木头漂浮在游泳池中，若把木头从船上抛入水中（木头仍漂浮）",
                    "池中水面保持不变",
                ),
            ]
        )
        is_iron = "铁块" in boat_case[0]
        return kc_spec(
            stem_zh=f"{boat_case[0]}，物体不吸水，忽略水花和溢出，比较初末静止状态，水面高度怎样变化：",
            stem_en=f"A floating boat unloads {'an iron block that sinks' if is_iron else 'a log that floats'} into the pool. Ignore splashes and overflow. How does the final water level compare?",
            correct_zh=boat_case[1],
            correct_en="Pool water drops" if is_iron else "Pool water stays unchanged",
            distractors_zh=[
                "池中水面保持不变" if is_iron else "池中水面上升",
                "无法比较，取决于物体在船内的位置",
                "池中水面下降" if not is_iron else "池中水面上升",
            ],
            distractors_en=[
                "Level unchanged" if is_iron else "Level rises",
                "Depends on its position inside the boat",
                "Level rises" if is_iron else "Level falls",
            ],
            misc_codes=(
                "jp_ice_melt_level_err",
                "jp_buoyancy_v_disp_mix",
                "jp_float_sink_density_err",
            ),
            explanation_zh="比较总浮力变化即可判断总 $V_\\text{排}$：抛出沉底铁块后，总浮力由 $G_\\text{总}$ 减小为 $G_\\text{船}+F_\\text{浮铁} < G_\\text{总}$，故 $V_\\text{排}$ 减小液面降；抛出漂浮木头前后总浮力始终等于总重，液面不变。",
            explanation_en="Compare total buoyant force before vs after: sinking iron reduces total $F_b$ (drops level); floating wood keeps $F_b = G_\\text{total}$ (level unchanged).",
            steps_zh=(
                "把“船+物体”看作整体比较总浮力前后变化",
                "由 $V_\\text{排总} = F_\\text{浮总}/(\\rho_\\text{水}g)$ 关联液面升降",
                f"得出结论：{boat_case[1]}",
            ),
        )
    case = rng.choice(
        [
            ("纯冰块漂浮在纯水中", "液面不变，熔成的水与原来排开的水等质量、等体积"),
            ("纯冰块漂浮在浓盐水中", "液面上升，熔成的水与原来排开的盐水等质量但体积更大"),
            (
                "内部冻有小石块的冰块漂浮在纯水中，石块不吸水，熔化后石块完全浸没并沉底",
                "液面下降，沉底石块的体积小于与石块等重的水的体积",
            ),
        ]
    )
    return kc_spec(
        stem_zh=f"关于“{case[0]}”，忽略温度变化和混合引起的体积变化，无液体溢出。冰完全熔化、重新静止后，哪一项对液面的变化和原因都判断正确？",
        stem_en=f"When {'ice with a nonabsorbent stone that then sinks fully in fresh water' if '石块' in case[0] else 'pure ice in brine' if '盐' in case[0] else 'pure ice in fresh water'} floats and then melts, which option gives the correct level change and the correct reason? Ignore thermal expansion, mixing volume effects and overflow.",
        correct_zh=case[1],
        correct_en=(
            "Level falls because the sunken stone occupies less volume than an equal weight of water"
            if "石块" in case[0]
            else "Level rises because meltwater has equal mass but greater volume than the brine displaced"
            if "盐" in case[0]
            else "Level unchanged because meltwater and initially displaced water have equal mass and volume"
        ),
        distractors_zh=[
            "液面不变，因为冰熔化前后的体积相等",
            "液面上升，因为冰熔成水后质量增大了",
            "液面下降，因为冰熔化前的整个体积都应算作排液体积",
        ],
        distractors_en=[
            "The level is unchanged because the ice and its meltwater have equal volumes",
            "It rises because melting increases mass",
            "It drops because the entire ice volume was displaced",
        ],
        misc_codes=("jp_ice_melt_level_err", "jp_balance_scale_mass_err", "jp_buoyancy_v_disp_mix"),
        explanation_zh="统一比较熔化前总 $V_\\text{排}$ 与熔化后冰化水体积加杂质沉底/漂浮排水体积：$V_\\text{前}=G_\\text{总}/(\\rho_\\text{液}g)$。纯冰在纯水中熔化，熔成水的体积就等于原排水体积。盐水里 $\\rho_\\text{液}>\\rho_\\text{水}$ 故化水体积更大液面升；含石块沉底后 $F_\\text{浮}<G_\\text{石}$ 故总排水变小液面降。",
        explanation_en="Compare $V_\\text{disp,before} = G/(\\rho_\\text{liq} g)$ with the meltwater volume plus any submerged stone. Equal masses of water occupy equal volumes. Meltwater occupies more volume than the displaced brine, and a sunken stone less than its weight in water.",
        steps_zh=(
            "漂浮时排开液体的质量等于漂浮物的总质量。先求这部分液体的体积。",
            "熔化后分别计入冰化成水的体积和沉底石块的体积，再与原排水体积比较。"
            if "石块" in case[0]
            else "冰化成水后的质量如何？比较熔成的水和原先排开的液体的密度。",
            f"得出结论：{case[1]}",
        ),
    )


def _jp_u07_t13_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        return kc_spec(
            stem_zh="用下端密封、配重后能竖直漂浮的等截面吸管自制简易密度计，为了在吸管外壁标出准确的密度刻度（如 $1.0\\text{ g/cm}^3$ 与 $0.8\\text{ g/cm}^3$），下列标定操作与刻度线位置判断正确的是：",
            stem_en="When calibrating a weighted uniform straw hydrometer for $1.0\\text{ g/cm}^3$ and $0.8\\text{ g/cm}^3$, which procedure and mark positions are right?",
            correct_zh="先分别直立漂浮在纯水和酒精中标出液面位置，$0.8$ 刻度线在 $1.0$ 刻度线的上方",
            correct_en="Float in pure water and alcohol. The 0.8 mark sits above the 1.0 mark",
            distractors_zh=[
                "先分别漂浮在纯水和酒精中标出位置，$0.8$ 刻度线在 $1.0$ 刻度线的下方",
                "只需测出 $1.0$ 和 $0.8$ 两点，再在吸管上按相等厘米间距均分即可得准确刻度",
                "标定 $1.0$ 和 $0.8$ 时分别调配重使浸深相同，两个值共用一条线",
            ],
            distractors_en=[
                "Float in pure water and alcohol. The 0.8 mark sits below the 1.0 mark",
                "Mark 1.0 and 0.8 by flotation and divide the gap uniformly for equal density steps",
                "Adjust ballast separately so 1.0 and 0.8 have the same immersion depth and share a mark",
            ],
            misc_codes=(
                "jp_hydrometer_scale_dir_err",
                "jp_formula_causal_reverse",
                "jp_ctrl_var_uncontrolled",
            ),
            explanation_zh="液体密度越小，密度计就浸入得越深，所以液面位置更高，即 $0.8$ 刻度线在 $1.0$ 刻度线之上（上小下大）；又因 $h \\propto 1/\\rho$ 非线性，刻度上疏下密不均匀。",
            explanation_en="Lower density submerges deeper, placing 0.8 above 1.0; $h \\propto 1/\\rho$ makes spacing non-uniform.",
            steps_zh=(
                "要标定刻度，先找密度已知的几种液体。",
                "利用同一密度计在不同液体中漂浮时的受力平衡，比较浸入长度。",
                "先分别直立漂浮在纯水和酒精中标出液面位置，$0.8$ 刻度线在 $1.0$ 刻度线的上方",
            ),
        )
    is_stable, goal = rng.choice(
        [
            (True, "使吸管能在液体中竖直漂浮不倾倒"),
            (False, "增大相邻密度刻度间距（总质量不变且仍能竖直漂浮）"),
        ]
    )
    ans = (
        "在吸管底端塞入适量细铁丝或小钢珠以降低重心"
        if is_stable
        else "换用更细、横截面积 $S$ 更小的吸管"
    )
    return kc_spec(
        stem_zh=f"跨学科实践“用吸管制作微型密度计”中，为实现“{goal}”，下列改进做法及其物理依据正确的是：",
        stem_en="How do you keep a straw hydrometer upright?"
        if is_stable
        else "How do you increase scale spacing at the same total mass while maintaining stable flotation?",
        correct_zh=ans,
        correct_en="Lower center of mass with ballast at bottom"
        if is_stable
        else "Use a thinner straw with a smaller cross section",
        distractors_zh=[
            "总质量不变时换粗吸管，认为这样既能增大排水体积又能拉开刻度",
            "把铁丝配重缠绕固定在吸管最顶端以保持平衡",
            "在水线下方打孔让管内进水，使总质量随液体变化",
        ],
        distractors_en=[
            "Use a thicker straw to displace more liquid and increase spacing at fixed mass",
            "Put ballast at the top",
            "Let liquid enter below the waterline to vary total mass",
        ],
        misc_codes=(
            "jp_hydrometer_scale_dir_err",
            "jp_float_sink_density_err",
            "jp_ctrl_var_uncontrolled",
        ),
        explanation_zh="密度计底端配重可以降低重心并使它竖直稳定漂浮；换用更细吸管（截面积 $S$ 更小）能在相同 $\\Delta V_\\text{排}$ 下拉大液面变化 $\\Delta h$，使刻度线更稀疏清晰。",
        explanation_en="Bottom ballast stabilizes vertical floating; smaller cross-section $S$ amplifies height changes $\\Delta h = \\Delta V/S$.",
        steps_zh=(
            "明确改进目标（稳度 vs 灵敏度）",
            "联系重心稳度或公式 $h = V_\\text{排}/S$",
            f"选定：{ans}",
        ),
    )


def _jp_u08_t01_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    G = rng.choice([20, 30])
    h = rng.choice([2, 3])
    s_horiz = rng.choice([5, 10])
    work = G * h
    if unseen:
        f_drag = rng.choice([10, 15])
        d_drag = rng.choice([4, 6])
        w_drag = f_drag * d_drag
        return kc_spec(
            stem_zh=f"某同学用 ${f_drag}\\text{{ N}}$ 的水平拉力拉着重 ${G}\\text{{ N}}$ 的木箱沿水平地面匀速滑行了 ${d_drag}\\text{{ m}}$，此过程中重力和水平拉力对木箱所做的功分别为：",
            stem_en=f"A ${f_drag}\\text{{ N}}$ horizontal pull drags a ${G}\\text{{ N}}$ crate ${d_drag}\\text{{ m}}$ across a level floor. Work by gravity and pull:",
            correct_zh=f"重力做功 $0\\text{{ J}}$，拉力做功 ${w_drag}\\text{{ J}}$",
            correct_en=f"Gravity $0\\text{{ J}}$, pull ${w_drag}\\text{{ J}}$",
            distractors_zh=[
                f"重力做功 ${G * d_drag}\\text{{ J}}$，拉力做功 ${w_drag}\\text{{ J}}$",
                f"重力做功 $0\\text{{ J}}$，拉力做功 ${(G + f_drag) * d_drag}\\text{{ J}}$",
                f"重力做功 $0\\text{{ J}}$，拉力做功 ${w_drag / 1000:g}\\text{{ J}}$",
            ],
            distractors_en=[
                f"Gravity {G * d_drag} J, pull {w_drag} J",
                f"Gravity 0 J, pull {(G + f_drag) * d_drag} J",
                f"Gravity 0 J, pull {w_drag / 1000:g} J",
            ],
            misc_codes=(
                "jp_work_zero_perp_miss",
                "jp_gravity_dir_mass_mix",
                "jp_si_area_vol_unit_err",
            ),
            explanation_zh=f"重力方向竖直向下，木箱在竖直方向没有移动距离（与水平位移垂直），故重力做功 $0\\text{{ J}}$；水平拉力与位移同向，做功 $W = Fs = {f_drag}\\times{d_drag} = {w_drag}\\text{{ J}}$。",
            explanation_en=f"Gravity is perpendicular to horizontal motion ($W_G=0$); horizontal pull does $W = Fs = {w_drag}$ J.",
            steps_zh=(
                "先确定题目所问的两个力分别沿什么方向。",
                "对每个力都要看物体沿这个力的方向移动了多少距离。",
                f"重力做功 $0\\text{{ J}}$，拉力做功 ${w_drag}\\text{{ J}}$",
            ),
        )
    return kc_spec(
        stem_zh=f"某起重机把重为 ${G}\\text{{ N}}$ 的货箱先从地面匀速竖直抬高 ${h}\\text{{ m}}$，然后用竖直吊绳吊着货箱水平匀速向前移动了 ${s_horiz}\\text{{ m}}$。忽略转段过程，求两段中吊绳对货箱所做的总功：",
        stem_en=f"A crane steadily lifts a ${G}\\text{{ N}}$ box vertically by ${h}\\text{{ m}}$ and then moves it horizontally at constant speed with a vertical cable over ${s_horiz}\\text{{ m}}$ at constant height. Ignoring the transition, find total work by the cable over these two stages:",
        correct_zh=f"${work}\\text{{ J}}$",
        correct_en=f"${work}\\text{{ J}}$",
        distractors_zh=[
            f"${G * (h + s_horiz)}\\text{{ J}}$",
            f"${G * s_horiz}\\text{{ J}}$",
            "$0\\text{ J}$",
        ],
        distractors_en=[
            f"${G * (h + s_horiz)}$ J",
            f"${G * s_horiz}$ J",
            "0 J",
        ],
        misc_codes=("jp_work_zero_perp_miss", "jp_gravity_dir_mass_mix", "jp_inertia_force_miscon"),
        explanation_zh=f"竖直抬高阶段 $W_1 = Gh = {G}\\times{h} = {work}\\text{{ J}}$；水平匀速段绳的拉力竖直向上、位移水平向前（两者垂直 $90^\\circ$），不做功 $W_2 = 0\\text{{ J}}$，总功 ${work}\\text{{ J}}$。",
        explanation_en=f"Lifting does $W_1 = Gh = {work}$ J; horizontal carry has vertical force perpendicular to horizontal displacement ($W_2 = 0$).",
        steps_zh=(
            "把匀速提升和水平匀速移动分开，分别标出吊绳拉力和货箱位移的方向。",
            "提升时先由平衡条件找出拉力。水平移动时货箱在拉力方向上有位移吗？",
            f"提升时做功 $Gh={G}\\times {h}={work}\\text{{ J}}$。水平段拉力与位移垂直，做功为零，因此两段总功为 ${work}\\text{{ J}}$。",
        ),
    )


def _jp_u08_t07_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        return kc_spec(
            stem_zh="考察不计自重和摩擦的理想杠杆，不另加外力或利用储存的能量。关于杠杆的力臂及“省力杠杆”与“费力杠杆”的本质判断，下列说法符合力学原理的是：",
            stem_en="For an ideal lever without other energy input, regarding lever arms and mechanical advantage of levers, which statement is physically accurate?",
            correct_zh="力臂是支点到力的作用线的垂直距离，且使用这样的杠杆不能既省力又省距离",
            correct_en="Lever arm is perpendicular distance from fulcrum to line of action; no lever saves both force and distance",
            distractors_zh=[
                "力臂就是支点到力的作用点之间的杠杆实际长度",
                "使用省力杠杆既可以省力又能够省距离，还可以省功",
                "两段承重绳竖直平行时，理想动滑轮相当于等臂杠杆",
            ],
            distractors_en=[
                "Lever arm is rod length to point of application",
                "Force-multiplying lever saves both force and distance",
                "An ideal moving pulley with two vertical strands acts as an equal-arm lever",
            ],
            misc_codes=(
                "jp_lever_arm_rod_len",
                "jp_mech_efficiency_err",
                "jp_lever_balance_torque_err",
            ),
            explanation_zh="从支点向力的作用线作垂线，垂线段的长度就是力臂。力的作用线穿过支点时，即使作用点离支点很远，力臂也为零。题设理想杠杆没有额外能量来源，输入功等于输出功。要用较小的力完成同样的功，动力作用点沿力方向就要移动更长的距离。",
            explanation_en="Measure the lever arm perpendicular to the line of action from the pivot. In an ideal lever with no other energy input, reducing the force for the same work requires a greater displacement along the force.",
            steps_zh=(
                "在示意图上标出支点、作用点和力的作用线。",
                "保持作用点不动，只改变力的方向，转动效果会怎样？再用功的关系检查能否同时减少力和移动距离。",
                "力臂是支点到力的作用线的垂直距离。理想杠杆的输入功等于输出功，不能同时省力和省距离。",
            ),
        )
    ex = rng.choice(
        ["镊子（手指在中部用力，尖端夹物）", "羊角锤起钉（手握长柄末端，支点靠近钉子）"]
    )
    is_effort_more = "镊子" in ex
    if is_effort_more:
        ans = "费力杠杆，费力但省距离"
        ans_en = "Effort-disadvantage lever that saves distance"
        d_zh = [
            "省力杠杆，既省力又省距离",
            "省力杠杆，动力臂大于阻力臂",
            "等臂杠杆，力臂等于杆的物理长度",
        ]
        d_en = [
            "Force-multiplying lever that saves both force and distance",
            "Force-multiplying lever with longer effort arm",
            "Equal-arm lever with arm equal to rod length",
        ]
    else:
        ans = "省力杠杆，省力但费距离"
        ans_en = "Force-multiplying lever that costs distance"
        d_zh = [
            "省力杠杆，既省力又省距离",
            "费力杠杆，动力臂比阻力臂短",
            "等臂杠杆，力臂等于杆的物理长度",
        ]
        d_en = [
            "Force-multiplying lever that saves both force and distance",
            "Force disadvantage because the effort arm is shorter",
            "Equal-arm lever with arm equal to rod length",
        ]
    return kc_spec(
        stem_zh=f"忽略摩擦和杆重，动力与阻力均垂直于各自的支点连线。依据杠杆平衡条件 $F_1 l_1 = F_2 l_2$ 分析，生活中常用的“{ex}”属于哪类杠杆及特点：",
        stem_en="With perpendicular forces, classify tweezers squeezed midway and gripping at their tips."
        if is_effort_more
        else "With perpendicular forces, classify a claw hammer pulling a nail with the pivot close to the nail and effort at the far end of the handle.",
        correct_zh=ans,
        correct_en=ans_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "jp_mech_efficiency_err",
            "jp_lever_balance_torque_err",
            "jp_lever_arm_rod_len",
        ),
        explanation_zh="先找支点 $O$ 和力的作用线，比较动力臂 $l_1$ 与阻力臂 $l_2$ 大小关系（用支点到力作用线的垂直距离，不能一律用整根杆长）；任何机械都不能省功。",
        explanation_en="Compare perpendicular lever arms $l_1$ vs $l_2$ from fulcrum to lines of action; no machine saves work.",
        steps_zh=(
            "找准支点并画动力与阻力作用线",
            "比较垂直力臂 $l_1$ 与 $l_2$ 大小（区分杆长）",
            f"判定：{ans}",
        ),
    )


def _jp_u08_t10_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    G = rng.choice([400, 600])
    n = rng.choice([2, 3])
    F = G // n + 50
    eta = Fraction(G, n * F)
    eta_pct = round(float(eta) * 100, 1)
    if unseen:
        g_pul = 100
        f_inv = (G + g_pul) // 2
        eta_inv = round(G / (2 * f_inv) * 100, 1)
        return kc_spec(
            stem_zh=f"不计绳重与摩擦，用动滑轮和定滑轮组成的滑轮组（竖直承重绳段数$n = 2$）匀速提升重 $G = {G}\\text{{ N}}$ 的物体，已知机械效率约为 ${eta_inv:.1f}\\%$，则绳端所用拉力 $F$ 及动滑轮重 $G_\\text{{动}}$ 分别约为多少（用给出的百分数估算，中间不取整，两个结果分别取整到牛顿）：",
            stem_en=f"A pulley with two vertical supporting strands (no rope weight/friction) lifts $G={G}\\text{{ N}}$ at the given approximate efficiency ${eta_inv:.1f}\\%$. Find rope pull $F$ and movable pulley weight using the displayed efficiency, rounding each final result to the nearest newton:",
            correct_zh=f"$F = {f_inv}\\text{{ N}}$，$G_\\text{{动}} = {g_pul}\\text{{ N}}$",
            correct_en=f"$F={f_inv}\\text{{ N}},\\ G_\\text{{pul}}={g_pul}\\text{{ N}}$",
            distractors_zh=[
                f"$F = {G // 2}\\text{{ N}}$，$G_\\text{{动}} = 0\\text{{ N}}$",
                f"$F = {f_inv * 2}\\text{{ N}}$，$G_\\text{{动}} = {g_pul}\\text{{ N}}$",
                f"$F = {f_inv}\\text{{ N}}$，$G_\\text{{动}} = {g_pul // 2}\\text{{ N}}$",
            ],
            distractors_en=[
                f"$F={G // 2}$ N, $G_\\text{{pul}}=0$ N",
                f"$F={f_inv * 2}$ N, $G_\\text{{pul}}={g_pul}$ N",
                f"$F={f_inv}$ N, $G_\\text{{pul}}={g_pul // 2}$ N",
            ],
            misc_codes=(
                "jp_mech_efficiency_err",
                "jp_pulley_rope_n_count",
                "jp_gravity_dir_mass_mix",
            ),
            explanation_zh=f"由 $\\eta = \\frac{{G}}{{nF}}$ 反解得 $F = \\frac{{{G}}}{{2\\times {eta_inv / 100:.4f}}} \\approx {f_inv}\\text{{ N}}$；再用未取整的拉力，由 $nF = G + G_\\text{{动}}$ 得 $G_\\text{{动}} = {G}/{eta_inv / 100:.4f} - {G} \\approx {g_pul}\\text{{ N}}$。",
            explanation_en=f"$F = G/(n\\eta) \\approx {f_inv}$ N, then $G_\\text{{pul}} = G/\\eta - G \\approx {g_pul}$ N.",
            steps_zh=(
                "由承重绳段数写出绳端与物体移动距离之间的关系。",
                "用有用功与总功之比求绳端拉力，再给动滑轮和重物整体列平衡方程。在两项结果算完前不要取整。",
                f"由 $\\eta = \\frac{{G}}{{nF}}$ 反解得 $F = \\frac{{{G}}}{{2\\times {eta_inv / 100:.4f}}} \\approx {f_inv}\\text{{ N}}$；再用未取整的拉力，由 $nF = G + G_\\text{{动}}$ 得 $G_\\text{{动}} = {G}/{eta_inv / 100:.4f} - {G} \\approx {g_pul}\\text{{ N}}$。",
            ),
        )
    return kc_spec(
        stem_zh=f"利用动滑轮竖直承重绳段数 $n = {n}$ 的滑轮组，将重 $G = {G}\\text{{ N}}$ 的货物匀速竖直提起 $2\\text{{ m}}$，所用绳端拉力 $F = {F}\\text{{ N}}$。该滑轮组的机械效率 $\\eta$（百分数保留一位小数）约为：",
        stem_en=f"A pulley system with $n={n}$ vertical supporting strands steadily lifts $G={G}\\text{{ N}}$ through $2$ m using pull $F={F}\\text{{ N}}$. Find mechanical efficiency to one decimal place in percent $\\eta$:",
        correct_zh=f"${eta_pct:.1f}\\%$",
        correct_en=f"${eta_pct:.1f}\\%$",
        distractors_zh=[
            f"${G / F * 100:.1f}\\%$",
            f"${round(100.0 - eta_pct, 1):.1f}\\%$",
            "$100.0\\%$",
        ],
        distractors_en=[
            f"${G / F * 100:.1f}\\%$",
            f"${100.0 - eta_pct:.1f}\\%$",
            "$100.0\\%$",
        ],
        misc_codes=("jp_pulley_rope_n_count", "jp_mech_efficiency_err", "jp_gravity_dir_mass_mix"),
        explanation_zh=f"竖直滑轮组有用功 $W_\\text{{有}}=Gh$，总功 $W_\\text{{总}}=Fs=F(nh)$，故 $\\eta = \\frac{{G}}{{nF}} = \\frac{{{G}}}{{{n}\\times{F}}} \\approx {eta_pct:.1f}\\%$。",
        explanation_en=f"$\\eta = W_\\text{{out}}/W_\\text{{in}} = G/(nF) = {G}/({n}\\times {F}) \\approx {eta_pct:.1f}\\%$.",
        steps_zh=(
            f"数清承重绳子段数 $n={n}$",
            "代入 $\\eta = G / (nF)$",
            f"算得 $\\eta \\approx {eta_pct:.1f}\\%$",
        ),
    )


def _jp_u09_t02_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        proc = rng.choice(
            [
                "反复弯折铁丝使弯折处发烫",
                "封闭打气筒出口，活塞迅速压缩空气使筒内空气升温（忽略热交换）",
            ]
        )
        return kc_spec(
            stem_zh=f"观察到“{proc}”。哪一项说明了内能改变的主要途径及它与另一种途径的联系？",
            stem_en=f"When {'a wire heats where it is repeatedly bent' if '铁丝' in proc else 'trapped air warms during rapid compression with negligible heat exchange'}, how does internal energy increase here and how else could it increase?",
            correct_zh="主要通过做功增加内能，热传递也能使物体的内能增加",
            correct_en="Work increases internal energy here. Heat transfer can also increase it",
            distractors_zh=[
                "通过热传递增加了物体含有的热量",
                "内能增加只能靠外界做功，且增加内能必然伴随升温",
                "物体升温是因为热量自发地从温度较低的周围环境传来",
            ],
            distractors_en=[
                "Heat transfer increases the amount of heat stored in the body",
                "Increasing internal energy requires external work and a rise in temperature",
                "Heat flows spontaneously from colder surroundings into the warmer object",
            ],
            misc_codes=(
                "jp_heat_contain_temp_mix",
                "domain_boundary_omitted",
                "jp_heat_transfer_energy_dir",
            ),
            explanation_zh="弯折铁丝、压缩空气打气都是克服阻力/压缩气体做功，把机械能转化为内能；热传递是内能的转移，两者改变内能等效。",
            explanation_en="Bending the wire or compressing the gas transfers energy by work. Heating due to a temperature difference can also increase internal energy.",
            steps_zh=(
                "先选定研究对象，再找出外界对它施加的力以及力作用下的形变。",
                "想一想，若想使同一物体的内能增加，还可以利用温度差做什么？",
                "主要通过做功增加内能，热传递也能使物体的内能增加",
            ),
        )
    stmt_ver = rng.choice(["冰水混合物在标准大气压下吸热熔化", "沸水在标准大气压下继续吸热汽化"])
    return kc_spec(
        stem_zh=f"观察到{stmt_ver}，两相仍共存。关于内能、温度和热量，哪一项可以解释这个现象？",
        stem_en=f"At normal pressure, {'ice melts' if '冰' in stmt_ver else 'boiling water vaporizes'} while both phases coexist. Which statement about internal energy, temperature and heat explains this?",
        correct_zh="吸热时温度可以不变，热量指热传递过程中传递的能量",
        correct_en="Heat can enter without a change in temperature. Heat is energy transferred due to a temperature difference.",
        distractors_zh=[
            "$0^\\circ\\text{C}$ 的冰块温度太低，因此它的内能为零",
            "熔化和汽化都要向外放热",
            "纯冰在熔点持续吸热熔化，温度一定随内能一起升高",
        ],
        distractors_en=[
            "Ice at 0°C has zero internal energy",
            "Both melting and vaporization release heat",
            "As ice melts at its melting point, its temperature must rise with its internal energy",
        ],
        misc_codes=(
            "jp_heat_contain_temp_mix",
            "jp_phase_change_heat_dir",
            "jp_crystal_melt_temp_rise",
        ),
        explanation_zh="在一定气压下，纯冰熔化或水沸腾时，两相共存期间温度可保持不变。热量记录的是热传递过程中传递的能量，不能把它当成物体储存的量。",
        explanation_en="Temperature can remain constant during melting or boiling at fixed pressure. Heat describes transfer, not storage.",
        steps_zh=(
            "核对气压、物态和物质是否处于相变过程中。",
            "把物体状态的变化与过程中传递的能量分开说明。",
            "吸热时温度可以不变，热量指热传递过程中传递的能量",
        ),
    )


def _jp_u09_t04_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    m = rng.choice([2, 3])
    t0 = rng.choice([20, 25])
    t1 = rng.choice([70, 75])
    dt = t1 - t0
    q_j = int(4200 * m * dt)
    q_wrong = int(4200 * m * t1)
    if unseen:
        m_w = 2
        t_start = rng.choice([50, 60])
        q_in_kj = rng.choice([420, 504])
        t_uncapped = t_start + round(q_in_kj / (4.2 * m_w), 1)
        return kc_spec(
            stem_zh=f"在 $1$ 标准大气压下，质量为 ${m_w}\\text{{ kg}}$、初温为 ${t_start}^\\circ\\text{{C}}$ 的纯水在敞口容器中吸收了 ${q_in_kj}\\text{{ kJ}}$ 的热量（已知 $c_\\text{{水}} = 4.2\\times 10^3\\text{{ J/(kg}}\\cdot^\\circ\\text{{C)}}$）。加热后仍有液态水且无过热，水的末温是：",
            stem_en=f"At $1\\text{{ atm}}$, ${m_w}\\text{{ kg}}$ of pure water in an open container at ${t_start}^\\circ\\text{{C}}$ absorbs ${q_in_kj}\\text{{ kJ}}$ ($c=4.2\\text{{ kJ/(kg}}\\cdot^\\circ\\text{{C)}}$). Liquid remains and there is no superheating. Find final water temperature:",
            correct_zh="$100^\\circ\\text{C}$",
            correct_en="$100^\\circ\\text{C}$",
            distractors_zh=[
                f"${t_uncapped:g}^\\circ\\text{{C}}$"
                if t_uncapped > 100
                else f"${t_start + q_in_kj / (4.2 * m_w**2):g}^\\circ\\text{{C}}$",
                f"${round(q_in_kj / (4.2 * m_w), 1):g}^\\circ\\text{{C}}$",
                f"${round(t_start + q_in_kj / 4.2, 1):g}^\\circ\\text{{C}}$",
            ],
            distractors_en=[
                f"${t_uncapped:g}^\\circ\\text{{C}}$"
                if t_uncapped > 100
                else f"${t_start + q_in_kj / (4.2 * m_w**2):g}^\\circ\\text{{C}}$",
                f"${round(q_in_kj / (4.2 * m_w), 1):g}^\\circ\\text{{C}}$",
                f"${round(t_start + q_in_kj / 4.2, 1):g}^\\circ\\text{{C}}$",
            ],
            misc_codes=(
                "jp_boil_pressure_temp_mix",
                "jp_specific_heat_dt_err",
                "formula_misapplied",
            ),
            explanation_zh=f"先算升到沸点 $100^\\circ\\text{{C}}$ 所需热量 $Q_\\text{{需}} = 4.2\\times {m_w}\\times(100-{t_start}) = {4.2 * m_w * (100 - t_start):g}\\text{{ kJ}} \\le {q_in_kj}\\text{{ kJ}}$，故水恰好达到沸点或已有部分汽化。因液态水仍存在且无过热，末温为 $100^\\circ\\text{{C}}$。",
            explanation_en="At 1 atm this input equals or exceeds the energy to reach boiling. Liquid water remains without superheating, so its temperature is 100°C.",
            steps_zh=(
                "按题给气压确定水的沸点，用初温和沸点的差计算升至沸点所需的热量。",
                "把所需热量与实际吸收的热量换成同一单位比较。达到沸点后还剩液态水吗？",
                f"升到沸点需要 ${4.2 * m_w * (100 - t_start):g}\\text{{ kJ}}$，不超过所吸收的 ${q_in_kj}\\text{{ kJ}}$。仍有液态水且无过热，末温为 $100^\\circ\\text{{C}}$。",
            ),
        )
    return kc_spec(
        stem_zh=f"已知水的比热容 $c_\\text{{水}} = 4.2\\times 10^3\\text{{ J/(kg}}\\cdot^\\circ\\text{{C)}}$。质量为 ${m}\\text{{ kg}}$ 的水从 ${t0}^\\circ\\text{{C}}$ 加热升高到 ${t1}^\\circ\\text{{C}}$，水吸收的热量 $Q_\\text{{吸}}$ 为：",
        stem_en=f"${m}\\text{{ kg}}$ of water is heated from ${t0}^\\circ\\text{{C}}$ to ${t1}^\\circ\\text{{C}}$ ($c=4200\\text{{ J/(kg}}\\cdot^\\circ\\text{{C)}}$). Find heat absorbed:",
        correct_zh=f"${q_j}\\text{{ J}}$",
        correct_en=f"${q_j}\\text{{ J}}$",
        distractors_zh=[
            f"${q_wrong}\\text{{ J}}$",
            f"${q_j // m}\\text{{ J}}$",
            f"${q_j // 1000}\\text{{ J}}$",
        ],
        distractors_en=[
            f"${q_wrong}\\text{{ J}}$",
            f"${q_j // m}\\text{{ J}}$",
            f"${q_j // 1000}\\text{{ J}}$",
        ],
        misc_codes=("jp_specific_heat_dt_err", "formula_misapplied", "jp_si_area_vol_unit_err"),
        explanation_zh=f"仔细区分“升高了”（直接就是 $\\Delta t$）与“升高到”（末温 $t_\\text{{末}}$）：这里 $\\Delta t = {t1} - {t0} = {dt}^\\circ\\text{{C}}$，故 $Q = cm\\Delta t = 4.2\\times 10^3\\times{m}\\times{dt} = {q_j}\\text{{ J}}$。",
        explanation_en=f"Heating TO ${t1}^\\circ\\text{{C}}$ gives $\\Delta t = {t1}-{t0} = {dt}^\\circ\\text{{C}}$, so $Q = cm\\Delta t = {q_j}$ J.",
        steps_zh=(
            f"辨别“升高到”指末温，先算 $\\Delta t = {t1}-{t0}={dt}^\\circ\\text{{C}}$",
            "代入 $Q = cm\\Delta t$",
            f"算出 ${q_j}\\text{{ J}}$",
        ),
    )


def _jp_u10_t05_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    use_small = rng.choice([True, False])
    idx = rng.choice([12, 16, 22])  # minor ticks from 0 (total 30 ticks)
    if unseen:
        if use_small:
            rng_a = "0\\text{–}0.6\\text{ A}"
            ans_a = round(idx * 0.02, 2)
            wrong_a = round(idx * 0.1, 1)
            div_a = 0.02
        else:
            rng_a = "0\\text{–}3\\text{ A}"
            ans_a = round(idx * 0.1, 1)
            wrong_a = round(idx * 0.02, 2)
            div_a = 0.1
        return kc_spec(
            stem_zh=f"双量程电流表（$0\\text{{–}}0.6\\text{{ A}}$ 与 $0\\text{{–}}3\\text{{ A}}$，表盘从零到满偏均分为 30 小格）接入电路时选用了 ${rng_a}$ 量程，指针指在从零起第 ${idx}$ 小格处。其分度值与示数分别是：",
            stem_en=f"A dual-range ammeter (30 equal divisions) wired to ${rng_a}$ points to tick {idx}. Find division and current:",
            correct_zh=f"分度值 ${div_a:g}\\text{{ A}}$，读数 ${ans_a:g}\\text{{ A}}$",
            correct_en=f"div ${div_a:g}\\text{{ A}}$, reading ${ans_a:g}\\text{{ A}}$",
            distractors_zh=[
                f"分度值 ${0.1 if use_small else 0.02:g}\\text{{ A}}$，读数 ${wrong_a:g}\\text{{ A}}$",
                f"分度值 ${div_a:g}\\text{{ A}}$，读数 ${round(ans_a - div_a, 2):g}\\text{{ A}}$",
                f"分度值 $0.5\\text{{ A}}$，读数 ${idx * 0.5:g}\\text{{ A}}$",
            ],
            distractors_en=[
                f"div ${0.1 if use_small else 0.02:g}$ A, reading ${wrong_a:g}$ A",
                f"div ${div_a:g}$ A, reading ${round(ans_a - div_a, 2):g}$ A",
                f"div 0.5 A, reading ${idx * 0.5:g}$ A",
            ],
            misc_codes=(
                "jp_meter_range_5x_read_err",
                "jp_ruler_zero_offset_miss",
                "jp_reading_parallax_div_err",
            ),
            explanation_zh=f"电流表大量程 $0\\text{{–}}3\\text{{ A}}$ 分度值 $0.1\\text{{ A}}$，小量程 $0\\text{{–}}0.6\\text{{ A}}$ 分度值 $0.02\\text{{ A}}$（恰为 5 倍关系）；第 ${idx}$ 格对应 ${ans_a:g}\\text{{ A}}$。",
            explanation_en=f"Range ${rng_a}$ gives ${div_a:g}$ A/tick, so tick {idx} reads ${ans_a:g}$ A.",
            steps_zh=(
                f"确认接线柱选中 ${rng_a}$",
                "看清电流表满偏值和总格数，用每格表示的电流乘指针偏转的格数。",
                f"分度值 ${div_a:g}\\text{{ A}}$，读数 ${ans_a:g}\\text{{ A}}$",
            ),
        )
    if use_small:
        rng_label = "0\\text{–}3\\text{ V}"
        ans_v = idx * 0.1
        wrong_v = idx * 0.5
        div_v = 0.1
    else:
        rng_label = "0\\text{–}15\\text{ V}"
        ans_v = idx * 0.5
        wrong_v = idx * 0.1
        div_v = 0.5
    return kc_spec(
        stem_zh=f"实验室双量程电压表（小量程 $0\\text{{–}}3\\text{{ V}}$，大量程 $0\\text{{–}}15\\text{{ V}}$，表盘从零到满偏均分为 30 小格）接在电路中时选用了 ${rng_label}$ 量程，指针指在从零刻度起第 ${idx}$ 小格处。此时分度值与正确读数分别是：",
        stem_en=f"A dual-range voltmeter (30 equal divisions total) is wired to ${rng_label}$ and reads tick {idx}. Find its division and voltage:",
        correct_zh=f"分度值 ${div_v:g}\\text{{ V}}$，读数 ${ans_v:g}\\text{{ V}}$",
        correct_en=f"div ${div_v:g}\\text{{ V}}$, reading ${ans_v:g}\\text{{ V}}$",
        distractors_zh=[
            f"分度值 ${0.5 if use_small else 0.1:g}\\text{{ V}}$，读数 ${wrong_v:g}\\text{{ V}}$",
            f"分度值 ${div_v:g}\\text{{ V}}$，读数 ${ans_v - div_v:g}\\text{{ V}}$",
            f"分度值 $1\\text{{ V}}$，读数 ${idx}\\text{{ V}}$",
        ],
        distractors_en=[
            f"div ${0.5 if use_small else 0.1:g}$ V, reading ${wrong_v:g}$ V",
            f"div ${div_v:g}$ V, reading ${ans_v - div_v:g}$ V",
            f"div 1 V, reading ${idx}$ V",
        ],
        misc_codes=(
            "jp_meter_range_5x_read_err",
            "jp_ruler_zero_offset_miss",
            "jp_reading_parallax_div_err",
        ),
        explanation_zh=f"读电表先看接线柱选定实际量程：${rng_label}$ 对应分度值为 ${div_v:g}\\text{{ V}}$，第 ${idx}$ 小格即 ${ans_v:g}\\text{{ V}}$，严防按错另一套 5 倍关系的刻度盘读数。",
        explanation_en=f"Check selected range first: ${rng_label}$ has ${div_v:g}$ V/tick, giving ${ans_v:g}$ V (avoid 5x range mismatch).",
        steps_zh=(
            f"先看接线柱确定接入 ${rng_label}$ 量程",
            "用选定量程的满偏值除以总格数，再看指针从零线起走了几格。",
            f"分度值 ${div_v:g}\\text{{ V}}$，读数 ${ans_v:g}\\text{{ V}}$",
        ),
    )


def _jp_u10_t10_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    r1, r2 = rng.choice([(6, 3), (12, 4), (10, 15)])
    r_par = Fraction(r1 * r2, r1 + r2)
    r_ser = r1 + r2
    if unseen:
        return kc_spec(
            stem_zh=f"将一个阻值为 $R_1 = {r1}\\ \\Omega$ 的电阻与另一未知电阻 $R_2$ 并联后，测得它们的等效总电阻为 $R_\\text{{并}} = {fmt_frac(r_par)}\\ \\Omega$，则未知电阻 $R_2$ 的阻值为：",
            stem_en=f"Resistor $R_1={r1}\\ \\Omega$ in parallel with unknown $R_2$ gives equivalent resistance ${fmt_frac(r_par)}\\ \\Omega$. Find $R_2$:",
            correct_zh=f"${r2}\\ \\Omega$",
            correct_en=f"${r2}\\ \\Omega$",
            distractors_zh=[
                f"${fmt_frac(r1 - r_par)}\\ \\Omega$",
                f"${fmt_frac(r1 * r_par / (r1 + r_par))}\\ \\Omega$",
                f"${fmt_frac(r_par)}\\ \\Omega$",
            ],
            distractors_en=[
                f"${fmt_frac(r1 - r_par)}\\ \\Omega$",
                f"${fmt_frac(r1 * r_par / (r1 + r_par))}\\ \\Omega$",
                f"${fmt_frac(r_par)}\\ \\Omega$",
            ],
            misc_codes=("jp_parallel_r_sum_trap", "formula_misapplied", "jp_ohm_local_mismatch"),
            explanation_zh=f"由 $\\frac{{1}}{{R_2}} = \\frac{{1}}{{R_\\text{{并}}}} - \\frac{{1}}{{R_1}}$ 解得 $R_2 = \\frac{{R_1 R_\\text{{并}}}}{{R_1 - R_\\text{{并}}}} = {r2}\\ \\Omega$。",
            explanation_en=f"From $1/R_2 = 1/R_p - 1/R_1$, we obtain $R_2 = {r2}\\ \\Omega$.",
            steps_zh=(
                "列出并联倒数公式 $\\frac{1}{R_\\text{并}} = \\frac{1}{R_1} + \\frac{1}{R_2}$",
                "移项通分并取倒数",
                f"解得 $R_2 = {r2}\\ \\Omega$",
            ),
        )
    return kc_spec(
        stem_zh=f"已知两个定值电阻 $R_1 = {r1}\\ \\Omega$、$R_2 = {r2}\\ \\Omega$。将它们并联后得到的等效总电阻 $R_\\text{{并}}$ 与原电阻大小比较分别是：",
        stem_en=f"Two resistors $R_1={r1}\\ \\Omega$ and $R_2={r2}\\ \\Omega$ are connected in parallel. Find equivalent resistance and compare:",
        correct_zh=f"$R_\\text{{并}} = {fmt_frac(r_par)}\\ \\Omega$，且总电阻小于其中任一支路电阻",
        correct_en=f"$R_\\text{{p}} = {fmt_frac(r_par)}\\ \\Omega$, smaller than both branches",
        distractors_zh=[
            f"$R_\\text{{并}} = {r_ser}\\ \\Omega$，总电阻等于两电阻之和",
            f"$R_\\text{{并}} = {fmt_frac(Fraction(1, r_par))}\\ \\Omega$，比两个支路电阻都小",
            f"$R_\\text{{并}} = {fmt_frac(Fraction(r1 + r2, 2))}\\ \\Omega$，介于 $R_1$ 与 $R_2$ 之间",
        ],
        distractors_en=[
            f"$R_\\text{{p}} = {r_ser}\\ \\Omega$, the sum of the two resistances",
            f"$R_\\text{{p}} = {fmt_frac(Fraction(1, r_par))}\\ \\Omega$, smaller than both branches",
            f"$R_\\text{{p}} = {fmt_frac(Fraction(r1 + r2, 2))}\\ \\Omega$, between the two resistances",
        ],
        misc_codes=("jp_parallel_r_sum_trap", "formula_misapplied", "domain_boundary_omitted"),
        explanation_zh=f"并联总电阻满足 $\\frac{{1}}{{R_\\text{{并}}}} = \\frac{{1}}{{{r1}}} + \\frac{{1}}{{{r2}}}$，务必取倒数得 $R_\\text{{并}} = \\frac{{{r1}\\times{r2}}}{{{r1}+{r2}}} = {fmt_frac(r_par)}\\ \\Omega$，相当于增大横截面积，总电阻必小于最小支路电阻。",
        explanation_en=f"Parallel formula $R_p = R_1 R_2 / (R_1 + R_2) = {fmt_frac(r_par)}\\ \\Omega < \\min(R_1, R_2)$.",
        steps_zh=(
            "列出并联电阻倒数和公式 $\\frac{1}{R} = \\frac{1}{R_1} + \\frac{1}{R_2}$",
            "求完倒数和一定要再次取倒数",
            f"核对结果 ${fmt_frac(r_par)}\\ \\Omega$ 小于 ${min(r1, r2)}\\ \\Omega$",
        ),
    )


def _jp_u10_t12_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        return kc_spec(
            stem_zh="电表理想，电源电压恒定且为正，各电阻均为有限正值，定值电阻 $R_1$ 与滑动变阻器 $R_2$ 并联，电流表 $A_1$ 测 $R_1$ 支路、$A_\\text{总}$ 测干路总电流，电压表 $V$ 测电源电压。当滑片移动使 $R_2$ 接入阻值变大时：",
            stem_en="Fixed $R_1$ and rheostat $R_2$ are in PARALLEL across a constant voltage $U>0$. Both resistances are positive. Ideal meters measure supply voltage $V$, current $A_1$ in the fixed branch and total current. When $R_2$ increases, how do $V$, $A_1$, and $A_\\text{tot}$ change?",
            correct_zh="$V$ 与 $A_1$ 示数均不变，$A_\\text{总}$ 示数变小",
            correct_en="$V$ and $A_1$ stay constant; $A_\\text{tot}$ decreases",
            distractors_zh=[
                "$V$ 示数不变，$A_1$ 示数变大、$A_\\text{总}$ 示数变小，因为 $R_1$ 支路分流增多",
                "$V$ 示数变大、$A_1$ 与 $A_\\text{总}$ 示数都变小，因为变阻器增大总电阻",
                "$V$ 示数不变，$A_1$ 与 $A_\\text{总}$ 示数同比例减小，因为电流按电阻反比分配",
            ],
            distractors_en=[
                "$V$ stays fixed, $A_1$ increases and $A_\\text{tot}$ decreases as more current goes through $R_1$",
                "$V$ increases while $A_1$ and $A_\\text{tot}$ decrease as total resistance rises",
                "$V$ stays fixed and both ammeter readings decrease in the same proportion due to current division",
            ],
            misc_codes=(
                "jp_series_parallel_id_err",
                "domain_boundary_omitted",
                "jp_ohm_local_mismatch",
            ),
            explanation_zh="并联各支路两端电压恒等于电源电压，因此 $I_1 = U/R_1$ 完全不变；$R_2$ 变大只减小 $I_2 = U/R_2$，使干路电流 $I_\\text{总}=I_1+I_2$ 变小。",
            explanation_en="In parallel across fixed $U$, $I_1=U/R_1$ is invariant while $I_2=U/R_2$ falls, decreasing $I_\\text{tot}$.",
            steps_zh=(
                "先确认电流表分别接在干路还是支路，电压表接在哪两点。",
                "电源电压不变时，改变一条并联支路会怎样影响另一支路？再列干路与支路电流关系。",
                "$V$ 与 $A_1$ 示数均不变，$A_\\text{总}$ 示数变小",
            ),
        )
    slide = rng.choice(["向右移动使接入电阻变大", "向左移动使接入电阻变小"])
    inc = "变大" in slide
    ans = (
        "总电阻变大→电流表示数变小→定值电阻 $R_1$ 两端电压变小，变阻器电压变大，且 $|\\Delta U_{2} / \\Delta I| = R_1$ 不变"
        if inc
        else "总电阻变小→电流表示数变大→定值电阻 $R_1$ 两端电压变大，变阻器电压变小，且 $|\\Delta U_{2} / \\Delta I| = R_1$ 不变"
    )
    return kc_spec(
        stem_zh=f"电表理想，电源电压恒定且为正，各电阻均为有限正值，定值电阻 $R_1$ 与滑动变阻器 $R_2$ 串联，电流表测总电流，电压表 $V_1$ 测 $R_1$ 电压、$V_2$ 测变阻器 $R_2$ 电压。滑片 $P$ {slide}时，各电表示数及 $|\\Delta U_{{2}} / \\Delta I|$ 变化正确的是：",
        stem_en=f"In a series circuit with ideal meters, constant $U>0$ and fixed $R_1>0$, rheostat resistance $R_2>0$ {'increases' if inc else 'decreases'}. What happens to current, voltages and $|\\Delta U_2/\\Delta I|$?",
        correct_zh=ans,
        correct_en=f"Current and $U_1$ {'fall' if inc else 'rise'}, $U_2$ {'rises' if inc else 'falls'}, and $|\\Delta U_2/\\Delta I|=R_1$",
        distractors_zh=[
            "滑片移动时，电源总电压也随之改变；$|\\Delta U_{2}/\\Delta I|$ 随 $R_2$ 改变",
            "定值电阻两端电压的变化方向与电流变化方向相反",
            "电流表在 $R_1$ 后端比前端读数偏小，因为流过 $R_1$ 消耗了一部分电流",
        ],
        distractors_en=[
            "Supply voltage changes and $|\\Delta U_2/\\Delta I|$ changes with $R_2$",
            "$U_1$ changes in the opposite direction to $I$",
            "Current just after $R_1$ is lower because the resistor uses up current",
        ],
        misc_codes=(
            "domain_boundary_omitted",
            "jp_ohm_local_mismatch",
            "jp_series_current_attenuate",
        ),
        explanation_zh="由 $U_{2} = U_\\text{总} - I R_1$ 可得 $|\\Delta U_{2} / \\Delta I| = R_1$（恒为定值）；滑片使接入阻值增大时总电流减小，$R_1$ 电压减小，变阻器电压反而增大。阻值减小时这三个变化方向都反转。",
        explanation_en="Since $U_2 = U_\\text{total} - I R_1$, $|\\Delta U_2 / \\Delta I| = R_1$ stays constant while $I$ and $U_1$ move opposite to $R_2$.",
        steps_zh=(
            "先判滑片移动后 $R_2$ 接入阻值及总电阻增减",
            "由 $I = U_\\text{总}/R_\\text{总}$ 判电流与 $R_1$ 电压",
            "利用 $U_2 = U_\\text{总} - IR_1$ 得 $|\\Delta U_2 / \\Delta I| = R_1$ 不变",
        ),
    )


def _jp_u11_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    topo = rng.choice(["两个电阻串联（电流处处相等）", "两个电阻并联（各支路电压相等）"])
    is_ser = "串联" in topo
    if unseen:
        return kc_spec(
            stem_zh="在电路仿真中，将标有「$220\\text{ V}\\; 100\\text{ W}$」的甲灯和「$220\\text{ V}\\; 25\\text{ W}$」的乙灯串联接在 $220\\text{ V}$ 电路中（忽略灯丝电阻随温度变化，以实际功率大小比较亮度），关于两灯电阻大小和实际亮度的比较正确的是：",
            stem_en="Assume constant resistance and use actual power to compare brightness. A $220\\text{ V}, 100\\text{ W}$ bulb (A) and a $220\\text{ V}, 25\\text{ W}$ bulb (B) are wired in series across $220\\text{ V}$. Compare resistance and brightness:",
            correct_zh="$R_\\text{乙} > R_\\text{甲}$，串联时乙灯（$25\\text{ W}$）实际功率更大、更亮",
            correct_en="$R_B > R_A$; in series bulb B (25 W) draws more power and glows brighter",
            distractors_zh=[
                "$R_\\text{甲} > R_\\text{乙}$，串联时甲灯（$100\\text{ W}$）实际功率更大、更亮",
                "$R_\\text{乙} > R_\\text{甲}$，但无论如何连接，额定功率大的甲灯（$100\\text{ W}$）永远更亮",
                "两灯串联分压各得 $110\\text{ V}$，因此两灯实际亮度完全相同",
            ],
            distractors_en=[
                "$R_A > R_B$; A (100 W) draws more power and glows brighter",
                "B has the higher resistance, but the 100 W rating makes A brighter for any connection",
                "The two bulbs each get 110 V in this series circuit and glow equally brightly",
            ],
            misc_codes=(
                "jp_power_series_parallel",
                "jp_rated_actual_bright_err",
                "jp_series_parallel_id_err",
            ),
            explanation_zh="由 $R = U_\\text{额}^2 / P_\\text{额}$ 知 $25\\text{ W}$ 乙灯电阻是 $100\\text{ W}$ 甲灯的 4 倍；串联电流相等，由 $P_\\text{实} = I^2 R$ 知电阻大的乙灯更亮。",
            explanation_en="From $R=U^2/P$, $R_B = 4 R_A$; in series ($I$ equal), $P = I^2 R$ makes B brighter.",
            steps_zh=(
                "先用额定电压与额定功率比较两灯的电阻。",
                "按题设把电阻看作不变。串联工作时两灯的哪一个量相等？应怎样比较实际功率？",
                "$R_\\text{乙} > R_\\text{甲}$，串联时乙灯（$25\\text{ W}$）实际功率更大、更亮",
            ),
        )
    ans = (
        "优选 $P = I^2 R$，因此时实际电功率与电阻成正比"
        if is_ser
        else "优选 $P = U^2 / R$，因此时实际电功率与电阻成反比"
    )
    wrong = (
        "优选 $P = U^2 / R$，电功率与电阻成反比"
        if is_ser
        else "优选 $P = I^2 R$，电功率与电阻成正比"
    )
    return kc_spec(
        stem_zh=f"比较纯电阻电路中 $R_1$ 与 $R_2$（$R_1 > R_2$）的实际电功率大小时，已知两电阻为“{topo}”，按串并联条件最宜选用的公式及比例结论是：",
        stem_en=f"For fixed resistors $R_1>R_2$ connected in {'series' if is_ser else 'parallel'}, which formula and power ratio follow from the shared quantity?",
        correct_zh=ans,
        correct_en="Use $P=I^2 R$, so $P\\propto R$"
        if is_ser
        else "Use $P=U^2/R$, so $P\\propto 1/R$",
        distractors_zh=[
            wrong,
            "无论串联还是并联，额定功率大的实际功率就一定更大",
            "直流电动机对外做功时，把线圈电阻当作 R 也可以直接用 $P = U^2/R$ 计算总功率",
        ],
        distractors_en=[
            "Use $P=U^2/R$, so $P\\propto 1/R$" if is_ser else "Use $P=I^2 R$, so $P\\propto R$",
            "The higher-rated resistor uses more power in both series and parallel connections",
            "Use $U^2/R$ with winding resistance for a DC motor delivering shaft power",
        ],
        misc_codes=(
            "jp_power_series_parallel",
            "jp_rated_actual_bright_err",
            "jp_joule_non_pure_r_err",
        ),
        explanation_zh="控制变量选公式：串联抓“电流 $I$ 相等”用 $P = I^2R$（$P\\propto R$）；并联抓“电压 $U$ 相等”用 $P = U^2/R$（$P\\propto 1/R$）；在直流电路中，电动机等非纯电阻的输入电功率可用 $P = UI$。",
        explanation_en="Match constant quantity: same $I$ in series -> $P=I^2 R$; same $U$ in parallel -> $P=U^2/R$.",
        steps_zh=(
            "找出题中两电阻相同的物理量。",
            "从 $P=UI$ 出发，用欧姆定律消去随电阻变化的那一项。",
            ans,
        ),
    )


def _jp_u11_t08_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    curr_a = rng.choice([2, 3, 4])
    res_ohm = rng.choice([10, 20])
    time_s = rng.choice([60, 100])
    heat_j = curr_a * curr_a * res_ohm * time_s
    if unseen:
        u_m = 24
        i_m = rng.choice([2, 3])
        r_m = 2
        t_m = 10
        w_m = u_m * i_m * t_m
        q_m = i_m * i_m * r_m * t_m
        w_mech = w_m - q_m
        return kc_spec(
            stem_zh=f"一台线圈电阻为 $R = {r_m}\\ \\Omega$ 的直流电动机接在 $U = {u_m}\\text{{ V}}$ 电源上稳定运转，除线圈焦耳热外忽略其他损耗，工作电流 $I = {i_m}\\text{{ A}}$，运行 ${t_m}\\text{{ s}}$ 内线圈产生的热量 $Q$ 和输出的机械能 $W_\\text{{机}}$ 分别为：",
            stem_en=f"A steady DC motor with only winding losses ($R={r_m}\\ \\Omega$) runs at $U={u_m}\\text{{ V}}, I={i_m}\\text{{ A}}$ for ${t_m}\\text{{ s}}$. Find coil heat $Q$ and mechanical output:",
            correct_zh=f"产热 $Q = {q_m}\\text{{ J}}$，机械能 $W_\\text{{机}} = {w_mech}\\text{{ J}}$",
            correct_en=f"Heat $Q = {q_m}\\text{{ J}}$, mechanical work $W_\\text{{mech}} = {w_mech}\\text{{ J}}$",
            distractors_zh=[
                f"产热 $Q = {w_m}\\text{{ J}}$，机械能 $W_\\text{{机}} = 0\\text{{ J}}$",
                f"产热 $Q = {u_m * u_m * t_m // r_m}\\text{{ J}}$，机械能 $W_\\text{{机}} = {w_mech}\\text{{ J}}$",
                f"产热 $Q = {q_m}\\text{{ J}}$，机械能 $W_\\text{{机}} = {w_m}\\text{{ J}}$",
            ],
            distractors_en=[
                f"Heat $Q = {w_m}\\text{{ J}}$, mechanical work $W_\\text{{mech}} = 0\\text{{ J}}$",
                f"Heat $Q = {u_m * u_m * t_m // r_m}\\text{{ J}}$, mechanical work $W_\\text{{mech}} = {w_mech}\\text{{ J}}$",
                f"Heat $Q = {q_m}\\text{{ J}}$, mechanical work $W_\\text{{mech}} = {w_m}\\text{{ J}}$",
            ],
            misc_codes=(
                "jp_joule_non_pure_r_err",
                "jp_ohm_local_mismatch",
                "domain_boundary_omitted",
            ),
            explanation_zh=f"非纯电阻用电器总电能 $W_\\text{{总}} = UIt = {w_m}\\text{{ J}}$，线圈焦耳热按 $Q = I^2Rt = {q_m}\\text{{ J}}$，输出机械能 $W_\\text{{机}} = W_\\text{{总}} - Q = {w_mech}\\text{{ J}}$。",
            explanation_en=f"Total $W = UIt = {w_m}$ J; heat $Q = I^2Rt = {q_m}$ J; mechanical $W - Q = {w_mech}$ J.",
            steps_zh=(
                f"算总电能 $W_\\text{{总}} = UIt = {w_m}\\text{{ J}}$",
                "把输入的电能分成线圈发热和机械能两部分。计算发热量时应使用线圈电阻。",
                f"线圈发热 $I^2 Rt={q_m}\\text{{ J}}$。按题设忽略其他损耗，机械能为 ${w_m}-{q_m}={w_mech}\\text{{ J}}$。",
            ),
        )
    return kc_spec(
        stem_zh=f"设工作期间电阻和电流稳定。某电炉丝电阻为 $R = {res_ohm}\\ \\Omega$，与几乎没有电阻的铜导线串联接在电路中，工作电流 $I = {curr_a}\\text{{ A}}$，通电时间 $t = {time_s}\\text{{ s}}$。电炉丝产生的热量及它比铜导线产生热量多的核心原因是：",
        stem_en=f"Assume constant resistance and steady current. A heating coil ($R={res_ohm}\\ \\Omega$) is in series with low-resistance copper leads at $I={curr_a}\\text{{ A}}$ for $t={time_s}\\text{{ s}}$. Find heat generated and why the coil produces more heat:",
        correct_zh=f"$Q = {heat_j}\\text{{ J}}$；串联时 $I$ 与 $t$ 相同，由 $Q = I^2Rt$ 知电炉丝电阻远大于铜导线故发热多得多",
        correct_en=f"$Q = {heat_j}\\text{{ J}}$; same $I, t$ in series means $Q = I^2Rt \\propto R$",
        distractors_zh=[
            f"$Q = {curr_a * res_ohm * time_s}\\text{{ J}}$",
            f"$Q = {heat_j}\\text{{ J}}$；通过电炉丝的电流比通过铜导线的电流大得多",
            f"$Q = {curr_a * curr_a * res_ohm}\\text{{ J}}$",
        ],
        distractors_en=[
            f"$Q = {curr_a * res_ohm * time_s}$ J",
            f"$Q = {heat_j}$ J; larger current in coil",
            f"$Q = {curr_a * curr_a * res_ohm}$ J",
        ],
        misc_codes=("formula_misapplied", "jp_series_current_attenuate", "jp_power_vs_work_mix"),
        explanation_zh=f"由焦耳定律 $Q = I^2Rt = {curr_a}^2\\times{res_ohm}\\times{time_s} = {heat_j}\\text{{ J}}$；铜导线与电炉丝串联电流和通电时间相等，电阻越大产热越多。",
        explanation_en=f"Joule's law $Q = I^2Rt = {heat_j}$ J; series components share $I$ and $t$, so larger $R$ produces vastly more heat.",
        steps_zh=(
            "找出电阻、通过的电流和通电时间，确认单位。",
            "按焦耳定律计算。比较不同导体时，还要检查电路连接方式能保证哪些量相同。",
            f"电炉丝产热 $Q={curr_a}^2\\times {res_ohm}\\times {time_s}={heat_j}\\text{{ J}}$。串联时电流和通电时间相同，铜线电阻小得多，所以产热少得多。",
        ),
    )


def _jp_u11_t10_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        p_ac = rng.choice([2200, 2640])
        p_oven = rng.choice([1760, 2200])
        i_tot = round((p_ac + p_oven) / 220, 1)
        return kc_spec(
            stem_zh=f"纸面模拟中，某家庭电路干路过流断路器额定电流为 $15\\text{{ A}}$（电压 $220\\text{{ V}}$），家中只开启了一台 ${p_ac}\\text{{ W}}$ 纯电阻电暖器和一台 ${p_oven}\\text{{ W}}$ 纯电阻电烤箱，二者均并联正常工作。若持续运行，哪一项指出了有数据支持的跳闸风险：",
            stem_en=f"In a 220 V circuit protected by a 15 A breaker, a ${p_ac}$ W resistive heater and ${p_oven}$ W resistive oven operate in parallel at rated power. Which trip risk is supported by the data?",
            correct_zh=f"总功率过大，干路电流 ${i_tot:g}\\text{{ A}} > 15\\text{{ A}}$",
            correct_en=f"Overload: total current $I = {i_tot:g}\\text{{ A}} > 15\\text{{ A}}$",
            distractors_zh=[
                f"两个支路的电流取平均，干路电流为 ${i_tot / 2:g}\\text{{ A}} < 15\\text{{ A}}$，没有过载风险",
                f"干路电流 ${i_tot:g}\\text{{ A}} > 15\\text{{ A}}$，足以证明插头处发生短路",
                "断路器能把总电流一直限制在 $15\\text{ A}$，没有过载风险",
            ],
            distractors_en=[
                f"Averaging both branch currents gives ${i_tot / 2:g}\\text{{ A}} < 15\\text{{ A}}$, so there is no overload risk",
                f"The total current ${i_tot:g}\\text{{ A}} > 15\\text{{ A}}$ proves there is a short circuit at the plug",
                "The breaker continuously clamps total current at 15 A so there is no overload risk",
            ],
            misc_codes=(
                "jp_series_parallel_id_err",
                "jp_short_open_state_mix",
                "jp_house_circuit_safe_err",
            ),
            explanation_zh=f"总电流超过额定值有过载风险，实际脱扣时间还取决于保护特性。本题中 $P_\\text{{总}} = {p_ac + p_oven}\\text{{ W}}$，总电流 $I = P_\\text{{总}}/220 = {i_tot:g}\\text{{ A}} > 15\\text{{ A}}$ 属于总功率过大。",
            explanation_en=f"Total power ${p_ac + p_oven}$ W draws ${i_tot:g}$ A $> 15$ A, so sustained overload could trip the breaker.",
            steps_zh=(
                f"累加同时工作的用电器总功率 ${p_ac + p_oven}\\text{{ W}}$",
                "按题给电压和总功率求干路电流，再和额定电流比较。仅凭这些数据能否确定实际脱扣时间？",
                f"干路电流为 ${i_tot:g}\\text{{ A}}$，超过额定的 $15\\text{{ A}}$。持续过载有跳闸风险，实际脱扣时间还取决于保护特性。",
            ),
        )
    focus = rng.choice(["带开关的白炽灯与三孔插座", "家庭总开关后大功率空调与照明灯"])
    return kc_spec(
        stem_zh=f"纸面分析家庭电路图，正对中国大陆常见单相三孔插座面板（单孔在上），照明使用单极开关（考查对象：{focus}），下列描述符合安全用电原则的是：",
        stem_en=f"In a mainland China household circuit diagram with a single-pole lighting switch, one earth contact at the top of a three-contact socket and {'a switched lamp and a three-pin socket' if '插座' in focus else 'an AC unit and a lamp'}, which rule holds when facing the socket?",
        correct_zh="开关接火线，三孔插座“左零右火上接地”，电器并联不超载",
        correct_en="Switch on live wire; 3-pin socket left-neutral, right-live, top-earth; appliances in parallel within wire ampacity",
        distractors_zh=[
            "只要灯已熄灭，就能断定灯头的全部触点都不带电",
            "从插座正面观察时，左孔为火线，右孔为零线",
            "家庭用电器互相独立工作，说明各支路是串联的",
        ],
        distractors_en=[
            "The lamp going dark proves that no contact in its holder can be live",
            "Left-live right-neutral socket",
            "Independent operation means the loads are connected in series",
        ],
        misc_codes=(
            "domain_boundary_omitted",
            "jp_house_circuit_safe_err",
            "jp_series_parallel_id_err",
        ),
        explanation_zh="照明支路的单极开关控制火线。正对中国大陆常见单相三孔插座面板（单孔在上），左孔接零线，右孔接火线，上孔接保护地线。各用电器独立并联，须防止过载。关灯不代表已经验明无电，实际安装和检修应由专业人员进行。",
        explanation_en="A single-pole switch controls live. The earth contact is at the top of the usual single-phase three-pin socket seen from the front. Avoid overload. Switching off a light does not establish safe isolation.",
        steps_zh=(
            "核对单极开关控制哪根线",
            "看清观察方向，再核对保护地线的位置",
            "区分独立用电器的连接方式与过载风险",
        ),
    )


def _jp_u12_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    side = rng.choice(["螺线管外侧正面电流方向向上", "螺线管外侧正面电流方向向下"])
    up = "向上" in side
    if unseen:
        end_pole = rng.choice(["左端吸引了小磁针的 S 极", "右端排斥了小磁针的 N 极"])
        is_left_n = "左端吸引" in end_pole
        return kc_spec(
            stem_zh=f"水平放置的密绕螺线管通电后，分别考察轴线上的相邻磁极，忽略其他磁场，观察到“{end_pole}”（螺线管绕向固定，正面电流方向统一判定）。用右手安培定则反推该螺线管的 N 极及正面导线中的电流方向分别是：",
            stem_en=f"Ignoring other fields, a horizontal solenoid {'attracts the S end of a compass at its left end' if is_left_n else 'repels the N end of a compass at its right end'}. Find the N pole and front-face current direction.",
            correct_zh=f"{'左' if is_left_n else '右'}端为 N 极；正面导线电流方向向{'上' if is_left_n else '下'}",
            correct_en=f"{'Left' if is_left_n else 'Right'} end N; front current {'up' if is_left_n else 'down'}",
            distractors_zh=[
                f"{'右' if is_left_n else '左'}端为 N 极；正面导线电流方向向{'上' if is_left_n else '下'}",
                f"{'左' if is_left_n else '右'}端为 N 极；正面导线电流方向向{'下' if is_left_n else '上'}",
                "没有给出电子移动方向就无法从磁极判断常规电流方向",
            ],
            distractors_en=[
                f"{'Right' if is_left_n else 'Left'} end N, front current {'up' if is_left_n else 'down'}",
                f"{'Left' if is_left_n else 'Right'} end N, front current {'down' if is_left_n else 'up'}",
                "The conventional current cannot be inferred without knowing the electron drift direction.",
            ],
            misc_codes=(
                "jp_magnet_pole_field_err",
                "jp_ampere_right_hand_err",
                "jp_charge_attract_current_err",
            ),
            explanation_zh=f"由磁极间作用规律（异名相吸、同名相斥）先锁定螺线管{'左' if is_left_n else '右'}端为 N 极；再用右手大拇指指向 N 极，弯曲四指在正面指向{'上' if is_left_n else '下'}即为电流方向。",
            explanation_en="Use magnetic pole interaction to find N pole, then point right thumb toward N pole to read front current direction.",
            steps_zh=(
                "利用“异名吸引/同名排斥”先定螺线管 N 极",
                "伸出右手使大拇指指向 N 极",
                f"{'左' if is_left_n else '右'}端为 N 极；正面导线电流方向向{'上' if is_left_n else '下'}",
            ),
        )
    pole = "左端为 N 极、右端为 S 极" if up else "左端为 S 极、右端为 N 极"
    wrong_pole = "左端为 S 极、右端为 N 极" if up else "左端为 N 极、右端为 S 极"
    return kc_spec(
        stem_zh=f"密绕螺线管的轴线水平，按左右对称的磁场模型，已知“{side}”。忽略其他磁场，用右手安培定则判断两端的磁极和管外中点正上方小磁针稳定后 N 极的指向。",
        stem_en=f"A symmetric, closely wound horizontal solenoid has front-facing current flowing {'upward' if up else 'downward'}. Using the right-hand grip rule, find its poles and compass N-pole above its midpoint, ignoring other fields:",
        correct_zh=f"{pole}；外上方小磁针 N 极指向{'右' if up else '左'}",
        correct_en=f"{'Left N, right S, needle points right' if up else 'Left S, right N, needle points left'}",
        distractors_zh=[
            f"{wrong_pole}；外上方小磁针 N 极指向{'左' if up else '右'}",
            f"{pole}；外上方小磁针 N 极与螺线管内部磁场同向指向{'左' if up else '右'}",
            "题中只给出了电流方向，未给出电子运动方向，所以无法判断磁极",
        ],
        distractors_en=[
            f"{'Left S, right N, needle points left' if up else 'Left N, right S, needle points right'}",
            "The poles follow the right-hand rule but the external compass points the same way as the internal field",
            "The conventional current cannot be inferred without knowing the electron drift direction.",
        ],
        misc_codes=(
            "jp_ampere_right_hand_err",
            "jp_mag_field_line_geomag_err",
            "jp_charge_attract_current_err",
        ),
        explanation_zh=f"伸出右手握住螺线管，让弯曲四指顺着正面{'向上' if up else '向下'}的电流方向，大拇指指向{'左' if up else '右'}端即为 N 极；磁体外部磁感线从 N 极出发回到 S 极，由对称性，中点正上方小磁针 N 极平行于轴线，朝 S 极所在的一侧。",
        explanation_en="Right-hand fingers follow current; thumb gives N pole. External field lines run N to S, so at this symmetric point the needle points parallel to the axis toward the S side.",
        steps_zh=(
            "用右手（非左手）四指顺着正面可见导线电流方向",
            "大拇指指向为螺线管 N 极",
            f"{pole}；外上方小磁针 N 极指向{'右' if up else '左'}",
        ),
    )


def _jp_u12_t05_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        app_case = rng.choice(
            [
                (
                    "普通非锁存电磁继电器（低压控制回路切换独立的工作回路）",
                    "利用电流的磁效应控制衔铁吸合",
                ),
                ("手摇交流发电机（摇动手柄使小灯泡发光）", "利用电磁感应原理"),
            ]
        )
        is_relay = "继电器" in app_case[0]
        return kc_spec(
            stem_zh=f"识别下列电磁装置「{app_case[0]}」的核心工作原理：",
            stem_en=f"Identify the principle behind {'a relay controlling a separate circuit' if is_relay else 'a hand-cranked AC generator lighting a lamp'}.",
            correct_zh=app_case[1],
            correct_en="An electromagnet pulls the armature (relay)"
            if is_relay
            else "Electromagnetic induction (generator)",
            distractors_zh=[
                "利用电磁感应现象直接产生高压控制信号"
                if is_relay
                else "利用通电导体在磁场中受力转动",
                "只看有没有线圈就能断定它靠电流发热来工作",
                "只需要永磁体持续供能，即使没有电流或机械输入也可以工作",
            ],
            distractors_en=[
                "Induction generates a high-voltage control signal"
                if is_relay
                else "Force on a current-carrying conductor turns the rotor",
                "The presence of a coil proves that it works by Joule heating",
                "A permanent magnet supplies continuous energy without electrical or mechanical input",
            ],
            misc_codes=(
                "jp_motor_vs_gen_principle",
                "jp_ctrl_var_uncontrolled",
                "domain_boundary_omitted",
            ),
            explanation_zh="继电器用电流的磁效应吸合衔铁。手摇发电机利用电磁感应，手对摇柄做功，装置输出电能。",
            explanation_en="Relays use current's magnetic effect (electromagnet); generators use Faraday induction.",
            steps_zh=(
                "区分“电流磁效应”“磁场对电流作用”“电磁感应”三大类",
                "查看装置是电磁铁吸合还是切割磁感线发电",
                f"确定：{app_case[1]}",
            ),
        )
    device = rng.choice(["无源动圈式话筒的拾音线圈", "动圈式扬声器的音圈和纸盆"])
    is_mic = "话筒" in device
    ans = (
        "属于电磁感应原理，装置中无电源，机械能转化为电能"
        if is_mic
        else "属于通电导体在磁场中受力运动原理，电路有电源输入，电能转化为机械能"
    )
    wrong = "属于通电导体在磁场中受力，需要电源" if is_mic else "属于电磁感应原理，无电源"
    return kc_spec(
        stem_zh=f"只考虑“{device}”的电磁转换过程，哪项正确说明其原理和主要能量转化方向？",
        stem_en=f"Which principle and energy change describe a {'moving-coil microphone' if is_mic else 'moving-coil speaker'}?",
        correct_zh=ans,
        correct_en="Induction, mechanical energy to electrical energy"
        if is_mic
        else "Magnetic force on a current, electrical energy to mechanical energy",
        distractors_zh=[
            wrong,
            "原理是电磁感应，但电能转化为机械能"
            if is_mic
            else "原理是电流在磁场中受力，但机械能转化为电能",
            "只要有磁铁和线圈，既不需要切割磁感线也不需要通电就能工作",
        ],
        distractors_en=[
            "Magnetic force on a powered coil"
            if is_mic
            else "Induction without an electrical supply",
            "Induction, electrical energy to mechanical energy"
            if is_mic
            else "Magnetic force, mechanical energy to electrical energy",
            "Neither motion nor current needed",
        ],
        misc_codes=("jp_motor_vs_gen_principle", "converse_confusion", "domain_boundary_omitted"),
        explanation_zh="动圈式话筒把声波机械振动变为感应电信号（无电源→电磁感应→机械能转电能，同发电机）；扬声器通电发声（有电流信号→受力运动→电能转机械能，同电动机）。",
        explanation_en="The moving-coil microphone generates a signal from motion (electromagnetic induction, like generator); speaker moves from current (like motor).",
        steps_zh=(
            "判断装置输入的是机械运动还是电能",
            "判断是线圈运动产生感应电信号，还是通电后线圈受力运动",
            ans,
        ),
    )


TEMPLATES.update(
    {
        "j_phys.u01.t01.s2": _jp_u01_t01_s2,
        "j_phys.u01.t03.s2": _jp_u01_t03_s2,
        "j_phys.u01.t05.s2": _jp_u01_t05_s2,
        "j_phys.u02.t02.s2": _jp_u02_t02_s2,
        "j_phys.u02.t05.s1": _jp_u02_t05_s1,
        "j_phys.u03.t01.s2": _jp_u03_t01_s2,
        "j_phys.u03.t07.s2": _jp_u03_t07_s2,
        "j_phys.u04.t04.s1": _jp_u04_t04_s1,
        "j_phys.u04.t08.s2": _jp_u04_t08_s2,
        "j_phys.u04.t11.s2": _jp_u04_t11_s2,
        "j_phys.u05.t02.s2": _jp_u05_t02_s2,
        "j_phys.u05.t03.s2": _jp_u05_t03_s2,
        "j_phys.u05.t05.s2": _jp_u05_t05_s2,
        "j_phys.u06.t04.s2": _jp_u06_t04_s2,
        "j_phys.u06.t07.s2": _jp_u06_t07_s2,
        "j_phys.u06.t09.s2": _jp_u06_t09_s2,
        "j_phys.u07.t01.s2": _jp_u07_t01_s2,
        "j_phys.u07.t02.s2": _jp_u07_t02_s2,
        "j_phys.u07.t03.s2": _jp_u07_t03_s2,
        "j_phys.u07.t03.s3": _jp_u07_t03_s3,
        "j_phys.u07.t04.s2": _jp_u07_t04_s2,
        "j_phys.u07.t05.s2": _jp_u07_t05_s2,
        "j_phys.u07.t06.s1": _jp_u07_t06_s1,
        "j_phys.u07.t06.s2": _jp_u07_t06_s2,
        "j_phys.u07.t07.s1": _jp_u07_t07_s1,
        "j_phys.u07.t08.s2": _jp_u07_t08_s2,
        "j_phys.u07.t09.s2": _jp_u07_t09_s2,
        "j_phys.u07.t10.s1": _jp_u07_t10_s1,
        "j_phys.u07.t10.s2": _jp_u07_t10_s2,
        "j_phys.u07.t11.s3": _jp_u07_t11_s3,
        "j_phys.u07.t12.s2": _jp_u07_t12_s2,
        "j_phys.u07.t13.s2": _jp_u07_t13_s2,
        "j_phys.u08.t01.s2": _jp_u08_t01_s2,
        "j_phys.u08.t07.s2": _jp_u08_t07_s2,
        "j_phys.u08.t10.s2": _jp_u08_t10_s2,
        "j_phys.u09.t02.s1": _jp_u09_t02_s1,
        "j_phys.u09.t04.s1": _jp_u09_t04_s1,
        "j_phys.u10.t05.s2": _jp_u10_t05_s2,
        "j_phys.u10.t10.s2": _jp_u10_t10_s2,
        "j_phys.u10.t12.s1": _jp_u10_t12_s1,
        "j_phys.u11.t02.s2": _jp_u11_t02_s2,
        "j_phys.u11.t08.s2": _jp_u11_t08_s2,
        "j_phys.u11.t10.s2": _jp_u11_t10_s2,
        "j_phys.u12.t02.s2": _jp_u12_t02_s2,
        "j_phys.u12.t05.s2": _jp_u12_t05_s2,
    }
)
