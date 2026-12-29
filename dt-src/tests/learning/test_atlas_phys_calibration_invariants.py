"""初高中物理常驻校准用例。直接读取学科资源，调用原有判分器与审计入口。

红线表中每行依次为标识、适用单元、错误表述、正确解释、边界或反例。
故意构造的错误只用于测试，绝不写回课程或冻结的规则表。
"""

from __future__ import annotations

from collections import Counter
from decimal import Decimal
from fractions import Fraction
from functools import cache
from graphlib import TopologicalSorter
import gzip
import hashlib
import html
from itertools import combinations
import json
import math
from pathlib import Path
import random
import re
import xml.etree.ElementTree as ET

import pytest

from deeptutor.learning.atlas import (
    get_atlas_registry,
    locate_sub_kc_in_edition,
    project_sub_kc_order,
)
from deeptutor.learning.atlas import invariants as inv
from deeptutor.learning.atlas import offline_tutor_store as tutor
from deeptutor.learning.atlas.choice_sanitizer import detect_option_spoiler_leak
from deeptutor.learning.atlas.diagnostic_templates import _generate_from_declarative_bank
from deeptutor.learning.atlas.kc_templates import KC_TEMPLATE_REGISTRY, render_checkpoint_mcq
from deeptutor.learning.atlas.kit_v2.geom_schema import validate_geom_scene
from deeptutor.learning.atlas.kit_v2.geom_solver import solve_scene
from deeptutor.learning.atlas.kit_v2.param_schemas import (
    clamp_and_validate_params,
    validate_params_strict,
)
from deeptutor.learning.atlas.kit_v2.scene_store import get_geom_scene
from deeptutor.learning.atlas.loader import AtlasRegistry
from deeptutor.learning.atlas.quality_gate import render_visualizer_template
from deeptutor.learning.stem_placement import _grade_placement_response
from deeptutor.services.practice.misconceptions import MISCONCEPTION_TAXONOMY
from deeptutor.services.practice.stem_verifiers import dispatch_stem_answer, physics
from deeptutor.services.practice.step_scaffold_runtime import (
    HintForbiddenInIndependentModeError,
    StepScaffoldRuntime,
    _grade_step_answer,
    _materialize_variant_row_spec,
    _normalize_raw_transfer_entry,
    _render_step_visualizer,
)
from scripts.audit_mastery_all10 import _enumerate_full_variant_envs

ATLAS = Path(inv.__file__).resolve().parent
J, H = "j_phys", "h_phys"
SUBJECTS = (J, H)

REDLINES = (
    (
        "h_phys_spring_instant_zero",
        {H: 3},
        "拉伸弹簧上的物块被释放时弹簧弹力突变为零",
        "理想轻弹簧在释放瞬间长度连续，形变未变，弹力大小不变。",
        "弹簧恢复原长时，弹力可以为零。",
    ),
    (
        "h_phys_xt_area_displacement",
        {H: 1, J: 1},
        "x-t 图像下方的面积表示位移",
        "从位置随时间变化的图中读取末位置和初位置，再相减得到位移。",
        "位置不变的物体在非零坐标处静止，图线下可以有面积。",
    ),
    (
        "h_phys_deflection_half_chord",
        {H: 10},
        "劣弧的偏向角等于弦切角的一半",
        "沿劣弧顺次比较两端切线的方向，转角等于所对圆心角。",
        "半圆轨迹的速度反向，偏转为一百八十度。",
    ),
    (
        "h_phys_ohmmeter_red_positive",
        {H: 7},
        "指针式欧姆表红表笔接内部电池正极",
        "按教材指针式欧姆表模型，电流由黑表笔流出，经待测电阻流入红表笔。",
        "测直流电压时，应按电压挡的极性判定表笔接法。",
    ),
    (
        "h_phys_neutral_plane_max_emf",
        {H: 11},
        "正弦发电机线圈经过中性面时感应电动势最大",
        "线圈平面垂直于磁场时，磁通量的绝对值最大，变化率为零。",
        "线圈平面平行于匀强磁场时，磁通量为零，电动势绝对值可最大。",
    ),
    (
        "h_phys_r_lt_r0_ep_decreases",
        {H: 12},
        "在 r<r0 时分子势能随距离增大而增大",
        "分子间距小于平衡间距时，随间距增大，斥力做正功，势能降低。",
        "间距略大于平衡间距时继续拉开，分子力做负功，势能增加。",
    ),
    (
        "h_phys_half_deflect_plus_half_rx",
        {H: 7},
        "并联半偏法把并联电阻写成 r1*rx/(r1+rx+0.5*rx)",
        "两电阻并联时，等效电阻的倒数是各支路电阻倒数之和。",
        "两个相同的表头并联时，等效电阻等于单个表头内阻的一半。",
    ),
    (
        "j_phys_inertia_is_force",
        {H: 3, J: 6},
        "以地面为参考，刹车时乘客受到惯性的作用",
        "车减速时乘客上身由于惯性仍有保持原来速度的趋势。",
        "车速不变时物体也有惯性。",
    ),
    (
        "h_phys_parallel_current_proportional",
        {H: 7, J: 10},
        "并联支路电流与各支路电阻成正比",
        "并联的定值电阻两端电压相同，电流与各自阻值成反比。",
        "两支路阻值相同时电流也相同。",
    ),
    (
        "h_phys_circular_vt_area_disp",
        {H: 4},
        "圆周运动的 v-t 速率图中，图线下的面积表示位移大小",
        "速率随时间图线下的面积给出路程。",
        "沿圆周走一圈回到原处，路程为周长，位移为零。",
    ),
    (
        "h_phys_cap_disconnected_u_const",
        {H: 6},
        "断开电源后拉开两极板电容器电压保持不变",
        "孤立且不漏电的电容器电荷量不变，极板间距增大时电容减小，电压升高。",
        "若几何形状、介质和电荷量都不变，电压可保持原值。",
    ),
    (
        "h_phys_shm_endpoint_half_t_zero",
        {H: 9},
        "简谐振子从端点经过 T/2 位移为零",
        "从端点出发经过半个周期，振子到达另一端点。",
        "从平衡位置出发，半个周期后又到平衡位置。",
    ),
    (
        "j_phys_contains_heat",
        {H: 12, J: 9},
        "高温物体含有很多热量",
        "内能是状态量，热量是传热过程中传递的能量。",
        "两物体温度相同，内能仍可能不同。",
    ),
    (
        "j_phys_hydrometer_scale_inverted",
        {J: 7},
        "常用密度计刻度上大下小",
        "常用漂浮式密度计的密度示数向下增大。",
        "换用密度较大的液体，密度计浸入液体的体积减小。",
    ),
    (
        "j_phys_pendulum_top_uniform_motion",
        {H: 3, J: 6},
        "小角度单摆在最高点时所有外力突然消失，摆球将做匀速直线运动",
        "小幅摆动的摆球在折返点瞬时静止，此刻若所有外力同时消失，它将保持静止。",
        "若在经过最低点时所有外力同时消失，摆球沿切线做匀速直线运动。",
    ),
    (
        "j_phys_headrest_braking_forward",
        {J: 6},
        "头枕在急刹车时能防止乘客向前倾",
        "汽车突然向前加速时，头枕可限制头部相对躯干向后运动。",
        "车辆制动时，乘客上身有保持原运动状态的趋势。",
    ),
    (
        "j_phys_pier_buoyancy",
        {H: 2, J: 7},
        "竖直等截面桥墩底面密封在河床仍受到浮力",
        "竖直柱体底面紧贴河床且没有水进入，竖直侧面所受水压的合力没有竖直分量。",
        "底面有水接触的浸没圆柱要另算上下表面的压力差。",
    ),
    (
        "h_phys_static_friction_never_works",
        {H: 5, J: 8},
        "静摩擦力一定不做功",
        "箱子在加速带上无相对滑动，带给箱子的静摩擦力可对箱子做正功。",
        "箱子在静止斜面上保持静止时，静摩擦力对箱子做功为零。",
    ),
    (
        "h_phys_voltmeter_parallel_resistor",
        {H: 7},
        "用小量程表头改装电压表应并联电阻",
        "表头串联适当电阻分担电压，可增大电压量程。",
        "改装完成的电压表与被测元件并联。",
    ),
    (
        "h_phys_coaxial_same_linear_v",
        {H: 4},
        "同轴固定的两轮边缘线速度相同",
        "同轴刚性连接的两轮角速度相等，边缘速率与半径成正比。",
        "两轮半径相同时，边缘速率也相同。",
    ),
    (
        "h_phys_top_rope_tension_inverted",
        {H: 4},
        "轻绳系球在竖直圆周最高点时 T=m(g-v²/R)",
        "最高点沿向下的半径列式 T+mg=mv²/R。",
        "速度平方等于 gR 时恰可零张力通过最高点。",
    ),
    (
        "h_phys_efield_toward_positive",
        {H: 6},
        "正点电荷单独产生的场强方向指向正电荷",
        "孤立正点电荷在周围的电场方向沿半径向外。",
        "负试探电荷在该场中所受的电场力指向场源。",
    ),
    (
        "h_phys_closed_cycle_zero_net_work",
        {H: 12},
        "气体循环过程的净功恒为零",
        "气体回到原态时内能变化为零，循环净功要看具体路径。",
        "按原路往返的准静态过程，两个方向的功恰好抵消。",
    ),
    (
        "h_phys_isobaric_expansion_cools",
        {H: 12},
        "定量理想气体等压膨胀时温度降低",
        "一定质量理想气体等压膨胀时绝对温度升高。",
        "若气体在等温条件下膨胀，温度保持不变。",
    ),
    (
        "j_phys_water_0_to_4_density_decreases",
        {H: 12, J: 5},
        "通常气压下纯水从 0°C 到 4°C 密度随温度升高而减小",
        "在通常大气压下，纯水在约四摄氏度时密度最大。",
        "从四摄氏度升至二十摄氏度，同一质量纯水的体积增大。",
    ),
    (
        "h_phys_half_life_missing_half",
        {H: 13},
        "按半衰期计算母核剩余质量 m=m_0^{t/T}",
        "经过两个半衰期，原有大量母核约剩四分之一。",
        "对单个原子核，不能预言它恰在一个半衰期内衰变。",
    ),
    (
        "h_phys_current_transformer_fewer_secondary",
        {H: 11},
        "把大电流变为小电流的电流互感器副线圈匝数比原线圈少",
        "理想电流互感器把大电流变为小电流时，副边匝数较多。",
        "理想降压变压器的副边匝数可以更少。",
    ),
    (
        "h_phys_electron_shorter_debroglie",
        {H: 13},
        "非相对论条件下动能相同时，电子的德布罗意波长比质子短",
        "动能相同且远低于电子静能时，电子动量更小，物质波波长更长。",
        "动量大小相同时，两者的物质波波长相等。",
    ),
    (
        "j_phys_myopia_screen_forward",
        {J: 4},
        "原来成清晰实像，凸透镜紧贴近视眼镜后应将光屏向前移动靠近透镜",
        "紧贴薄凹透镜后，若仍成实像，光屏需移到离镜组更远处。",
        "若镜组总焦度过小，调整光屏也可能接不到实像。",
    ),
    (
        "j_phys_b_ultrasound_energy_only",
        {J: 2},
        "B超检查利用的只是声波能量传递",
        "超声成像利用返回的声信号携带的界面和位置等信息。",
        "声波传递信息的同时也携带能量。",
    ),
    (
        "j_phys_household_fuse_before_main_switch",
        {J: 11},
        "按教材中总开关与熔断器分设的简图，顺序是电能表→保险丝→总开关",
        "教材中总开关和熔断器分设的简图按电能表、总开关、保险装置的顺序识读。",
        "将开关和过流保护做在同一器件内的示意图应另读。",
    ),
    (
        "j_phys_fiber_speed_equals_c",
        {H: 9, J: 12},
        "普通玻璃光纤中光的传播速度等于3×10⁸ m/s",
        "按透明介质的无色散近似，折射率为一点五时速度约为每秒两亿米。",
        "真空光速约为每秒三亿米。",
    ),
    (
        "h_phys_belt_same_omega",
        {H: 4},
        "无滑动皮带传动的大小轮角速度相等",
        "带不打滑时，接触处轮缘的速率相同，半径小的轮角速度较大。",
        "若两轮半径相同，角速度大小相等。",
    ),
    (
        "h_phys_ammeter_series_resistor",
        {H: 7},
        "用小量程表头改装电流表应串联电阻",
        "增大量程要给原表头并联分流电阻。",
        "改装后的整个电流表应串在待测支路中。",
    ),
    (
        "h_phys_ac_heat_avg_or_peak",
        {H: 11},
        "交流电通过定值电阻时计算焦耳热应使用平均值",
        "完整周期内发热量可用电流有效值的平方乘电阻和时间计算。",
        "正弦电流整周期平均值为零，却仍可使电阻发热。",
    ),
    (
        "h_phys_ac_cap_breakdown_eff_or_avg",
        {H: 11},
        "正弦交流电路中校核电容器耐压应使用有效值",
        "在题设给定瞬时耐压限值的模型内，要检查两端电压绝对值的最大值。",
        "相同有效值的方波与正弦波可以有不同峰值。",
    ),
    (
        "h_phys_elastic_pe_same_sign",
        {H: 5},
        "弹簧弹力做功与弹性势能变化同号",
        "理想轻弹簧弹力对外做的总功等于弹性势能减少量。",
        "从拉长恢复到原长，弹力可对物块做正功。",
    ),
    (
        "h_phys_projectile_v0_faster_land",
        {H: 4},
        "同一高度无阻力平抛时初速度越大落地越快",
        "从同一高度平抛到水平地面，落地时间由竖直运动决定。",
        "有竖直初速度时，到达地面的时间可随竖直分速度改变。",
    ),
    (
        "h_phys_flux_cos_plane_angle",
        {H: 10},
        "单匝磁通用线圈平面与磁场夹角的余弦值乘以磁感应强度和面积",
        "均匀磁场穿过平面时，有向磁通量用磁场与选定法线方向夹角的余弦计算。",
        "磁场平行于线圈平面时磁通量为零。",
    ),
    (
        "h_phys_photoelectric_intensity_ek",
        {H: 13},
        "入射光频率不变，增加光强会提高光电子最大初动能",
        "在理想单光子模型中，固定材料和超过阈值的频率，最大初动能与光强无关。",
        "在上述条件下增加光强，饱和光电流可以增大。",
    ),
    (
        "j_phys_st_horiz_uniform",
        {H: 1, J: 1},
        "位置 x-t 图像的水平线表示匀速前进",
        "位置随时间保持不变表示相对所选参考系静止。",
        "速度图中一段非零水平线对应匀速直线运动。",
    ),
    (
        "j_phys_grad_cyl_parallax_inverted",
        {J: 5},
        "向上增大的量筒刻度上俯视读数会偏小",
        "常见量筒上大下小，读水的体积时视线与凹液面最低处齐平，俯视会使读数偏大。",
        "仰视同一水面时读数偏小。",
    ),
    (
        "j_phys_below_zero_count_up",
        {J: 3},
        "从零刻度开始读零下刻度要从下往上数",
        "温度向上升高的液体温度计，零度线以下从零度线向下数格，温度写成负值。",
        "负五摄氏度比负十摄氏度高。",
    ),
    (
        "j_phys_infrasound_lithotripsy",
        {J: 2},
        "教材超声应用举例为次声波碎石",
        "超声波的频率高于通常人耳听觉范围的上限。",
        "次声波在通常听觉频率下限以下，不能只因听不见就当成超声波。",
    ),
    (
        "j_phys_lever_same_side_same_dir",
        {J: 8},
        "只有两竖直力和支点作用的水平杠杆，两力要在支点同侧同向施力才能平衡",
        "两个竖直力的作用线都在支点同一侧且力臂非零时，平衡要求转动效果相反。",
        "若力的作用线分居支点两侧，同向的力也可能平衡。",
    ),
    (
        "j_phys_total_energy_decreases",
        {H: 5, J: 9},
        "孤立系统机械能不守恒导致总能量减少",
        "孤立系统中，减少的机械能可转化为内能，总能量守恒。",
        "向外供能的非孤立系统自身能量可以减少。",
    ),
    (
        "j_phys_lens_f_2f_diminished",
        {J: 4},
        "凸透镜成像时 f<u<2f 成倒立缩小的实像",
        "凸透镜物距介于一倍与二倍焦距之间时，实物成倒立放大的实像。",
        "物距大于二倍焦距时才得到倒立缩小的实像。",
    ),
    (
        "h_phys_lorentz_does_work",
        {H: 10},
        "静磁场中的洛伦兹力会做功",
        "只受静磁场作用时，带电粒子的速率不变。",
        "加上电场，电场力可以改变粒子的动能。",
    ),
    (
        "h_phys_tir_sparse_to_dense",
        {H: 9},
        "光从光疏介质射向光密介质时会发生全反射",
        "透明介质间的全反射要求从折射率较大的介质入射，还要满足临界角条件。",
        "由玻璃垂直射向空气时，通常仍有透射光。",
    ),
    (
        "h_phys_vt_area_not_displacement",
        {H: 1, J: 1},
        "直线运动的 v-t 图像中有向面积不代表位移",
        "一维速度图的有向面积等于该时间段内的位移。",
        "若物体中途折返，路程要把各段位移大小相加。",
    ),
    (
        "h_phys_downstream_shortest_crossing",
        {H: 4},
        "河水匀速流动时顺着水流渡河航程最短",
        "船的静水速度大于流速时，船头适当偏向上游可使合速度垂直河岸，航程等于河宽。",
        "船头垂直河岸时，渡河时间最短，落点可能在下游。",
    ),
    (
        "h_phys_down_decel_light",
        {H: 3},
        "电梯内的人向下减速时失重",
        "向下减速时加速度向上，水平秤对人的支持力大于重力。",
        "若电梯向下加速且加速度小于重力加速度，人会处于失重状态。",
    ),
    (
        "h_phys_satellite_catchup_lcm",
        {H: 4},
        "同向同平面圆轨道上两颗卫星相距最近的周期等于周期比的最小公倍数",
        "相距最近到下一次相距最近，相对转角为一整圈，应用两角速度之差的绝对值。",
        "再次相距最近时，两颗卫星不一定都回到各自原来位置。",
    ),
    (
        "h_phys_flux_depends_on_turns",
        {H: 10},
        "求穿过线圈某一匝的磁通量必须乘以匝数",
        "同一匝的磁通只由磁场、面及其取向决定。",
        "每匝磁通相同时，总磁通链为单匝磁通与匝数的乘积。",
    ),
    (
        "h_phys_caliper_micrometer_swapped",
        {H: 7},
        "用普通外径螺旋测微器量管内径",
        "量程合适的游标卡尺可用内测量爪测量管内径。",
        "测细金属丝直径需要更小分度值时，可选合适的外径千分尺。",
    ),
    (
        "h_phys_alpha_closest_dist_inverted",
        {H: 13},
        "两个电荷量均为 q 的同号点电荷，固定其中一个，另一个从无穷远以动能 E 正面入射，最近距离 d=kE/q^2",
        "从远处入射的正电荷接近固定的同号点电荷时，正碰最近距离与入射动能成反比。",
        "若不是正面入射，最近点还可有切向速度。",
    ),
    (
        "h_phys_wave_stops_when_source_stops",
        {H: 9},
        "弹性绳上波源停止振动后波传播也会立即停止",
        "无耗散长绳上，已发出的波列仍会向前传播。",
        "固定地点的振动可在最后一个波峰和波尾通过后停止。",
    ),
    (
        "h_phys_nonuniform_efield_path_dependent",
        {H: 6},
        "在非均匀电场中，即使是静电场，路径选择会影响做功",
        "静电场力对同一电荷所做的功只由初末位置决定。",
        "改变终点，电势差可以改变，做功也可不同。",
    ),
    (
        "h_phys_turntable_heavier_slides_first",
        {H: 4},
        "水平转盘上半径和摩擦条件相同，质量较大的物块会先滑动",
        "匀速转盘上只靠静摩擦力提供向心力时，临界角速度与质量无关。",
        "摩擦条件相同而半径不同，外侧物块的临界角速度较小。",
    ),
    (
        "h_phys_force_is_scalar",
        {H: 2, J: 6},
        "摩擦力是标量",
        "摩擦力既有大小又有方向。",
        "把摩擦力的大小记为一个正数，不等于忽略其方向。",
    ),
    (
        "j_phys_gravity_perp_down",
        {J: 6},
        "放在斜面上的物体重力方向始终垂直向下，必与斜面垂直",
        "近地面重力方向竖直向下。",
        "在水平面上，重力方向恰好垂直于该面。",
    ),
    (
        "j_phys_motor_is_elec_to_mag",
        {J: 12},
        "直流电动机是电生磁现象的单独应用，无需外磁场对线圈施力",
        "直流电动机利用通电线圈在磁场中受力转动。",
        "电流产生磁场，可以利用这一现象制作电磁铁。",
    ),
    (
        "j_phys_boiling_temp_rises",
        {J: 3},
        "一定气压下纯水沸腾时温度会继续上升",
        "一定气压下纯水持续沸腾吸热，温度保持在沸点。",
        "气压改变时沸点可能改变。",
    ),
    (
        "j_phys_two_wire_rcd_imbalance",
        {J: 11},
        "只接触火线和零线就一定导致电流不平衡",
        "在只有火线流入、零线返回的模型中，两线电流可能仍相等，存在触电危险。",
        "另有电流经大地返回时，剩余电流可能非零。严禁人体试验。",
    ),
    (
        "j_phys_oxygen_half_vol_half",
        {J: 5},
        "固定容积的钢瓶里氧气用去一半体积也减半",
        "容积固定的氧气瓶用掉一半气体后，剩余气体仍充满整个瓶内空间。",
        "若活塞可移动，气体所占体积可以改变。",
    ),
    (
        "j_phys_four_stroke_two_strokes_work",
        {J: 9},
        "单缸四冲程汽油机每两个冲程完成一次做功",
        "正常工作的单缸四冲程汽油机每四个冲程有一次做功冲程。",
        "一个完整循环中曲轴转两周。",
    ),
    (
        "j_phys_series_burn_other_lit",
        {J: 10},
        "两灯泡串联，一盏灯丝烧毁断路，另一灯泡仍能亮",
        "单回路中一盏灯丝断开后，整个串联电路无持续电流。",
        "并联电路只有一条支路断开时，其余支路仍可能通电。",
    ),
)

# 判分器名、学段、题设、标准值、应接受的写法、应拒绝的作答。
CHECKER_CASES = (
    (
        "check_ac_transformer",
        H,
        "理想变压器空载，原副匝比5比1，输入正弦有效值220 V，副边有效值",
        "44 V",
        "44000 mV",
        "1100 V",
    ),
    (
        "check_acoustics_wave",
        J,
        "静止接收器的回声延迟0.2 s，声速340 m/s，反射面距离",
        "34 m",
        "3400 cm",
        "68 m",
    ),
    (
        "check_ampere_force",
        H,
        "0.5 T中垂直放置0.4 m直导线，通2 A，求安培力",
        "0.4 N",
        "400 mN",
        "0 N",
    ),
    (
        "check_apparent_weight",
        H,
        "质量50 kg，向下加速度2 m/s²，g取10 m/s²，求视重",
        "400 N",
        "0.4 kN",
        "600 N",
    ),
    (
        "check_archimedes_vdisp",
        J,
        "漂浮物总体积5 L，排水2 L，水密度1000 kg/m³，g取10 N/kg，求浮力",
        "20 N",
        "0.02 kN",
        "50 N",
    ),
    (
        "check_avg_velocity",
        J,
        "物体沿同一直线同向运动，两段路程相等，速率分别为10和5 m/s，求全程平均速度大小",
        "20/3 m/s",
        "24 km/h",
        "7.5 m/s",
    ),
    (
        "check_boiling_crystal",
        J,
        "水正在沸腾，降低水面上方气压，平衡沸点怎样变化",
        "降低",
        "降低。",
        "升高",
    ),
    (
        "check_brake_stop_time",
        H,
        "小车初速8 m/s，以2 m/s²的加速度大小匀减速至停后静止，求开始制动后5 s内的路程",
        "16 m",
        "1600 cm",
        "15 m",
    ),
    (
        "check_buoyancy_float_sink",
        J,
        "实心木球密度为水的一半，浮到水面静止，忽略表面张力",
        "漂浮",
        "漂浮。",
        "悬浮",
    ),
    (
        "check_capacitor_dynamic",
        H,
        "电容器断开后绝缘，极板电荷量2 μC，电容减至0.5 μF，求电压",
        "4 V",
        "4000 mV",
        "2 V",
    ),
    (
        "check_centripetal_net",
        H,
        "质量0.5 kg，转速对应角速度2 rad/s，半径3 m，求径向合力",
        "6 N",
        "6000 mN",
        "3 N",
    ),
    (
        "check_circuit_experiment",
        H,
        "内接法测得电压3 V和电流0.5 A，电流表内阻1 Ω，求待测电阻",
        "5 Ω",
        "0.005 kΩ",
        "6 Ω",
    ),
    (
        "check_circuit_fault_tree",
        J,
        "串联两灯均不亮，连接完好，电源正常，故障灯两端电压为电源电压",
        "断路",
        "断路。",
        "短路",
    ),
    ("check_circuit_topology", J, "两盏灯各自跨接同一对电源端子", "并联", "并联。", "串联"),
    ("check_closed_choice", J, "同种电荷间的作用", "相互排斥", "相互排斥。", "相互吸引"),
    (
        "check_closed_circuit_r",
        H,
        "电动势6 V，内阻1 Ω，外接2 Ω，求闭合电路电流",
        "2 A",
        "2000 mA",
        "3 A",
    ),
    (
        "check_collision_conservation",
        H,
        "等质量两球一维弹性正碰，入射3 m/s，靶球初静止，求靶球末速率",
        "3 m/s",
        "300 cm/s",
        "1.5 m/s",
    ),
    (
        "check_conveyor_block",
        H,
        "水平传送带速率6 m/s，静止物块以2 m/s²加速至共速，求相对位移大小",
        "9 m",
        "900 cm",
        "18 m",
    ),
    (
        "check_conveyor_plank_crit",
        H,
        "长板固定在地面，滑块以4 m/s滑入，减速大小2 m/s²，求临界板长",
        "4 m",
        "400 cm",
        "8 m",
    ),
    (
        "check_convex_lens",
        J,
        "实物放在凸透镜焦距和二倍焦距之间，清晰像性质",
        "倒立放大实像",
        "倒立放大实像。",
        "正立放大虚像",
    ),
    (
        "check_dynamic_circuit_rheostat",
        J,
        "恒压电源串接定值电阻，滑片移动使接入电阻增大，电流如何变化",
        "变小",
        "变小。",
        "变大",
    ),
    (
        "check_dynamic_eq",
        H,
        "10 N重物用绳悬挂，受水平力静止，绳与竖直方向夹角60°，求张力",
        "20 N",
        "20000 mN",
        "5 N",
    ),
    (
        "check_dynamic_equilibrium",
        H,
        "对称双绳与水平各成30°，共同静吊重40 N物体，求单绳拉力",
        "40 N",
        "0.04 kN",
        "20 N",
    ),
    (
        "check_efield_deflection",
        H,
        "带电粒子沿垂直场强方向射入，偏转加速度4 m/s²，2 s后侧移",
        "8 m",
        "800 cm",
        "16 m",
    ),
    (
        "check_electric_field",
        H,
        "取向右为正，负2 μC电荷受向右0.006 N电场力，场强分量",
        "−3000 N/C",
        "-3000 V/m",
        "3000 N/C",
    ),
    (
        "check_electromagnetism_rules",
        J,
        "闭合线圈中感应电流驱动灯泡，判别手摇器械",
        "发电机",
        "发电机。",
        "电动机",
    ),
    (
        "check_electrostatic_cap",
        H,
        "保持电容器两端电压6 V不变，电容加倍至2 μF，正极板电荷量",
        "12 μC",
        "0.012 mC",
        "6 μC",
    ),
    (
        "check_em_induction_rod",
        H,
        "长2 m棒绕端点转动，角速度3 rad/s，0.5 T垂直转动面，求电动势",
        "3 V",
        "3000 mV",
        "6 V",
    ),
    (
        "check_energy_dissipation",
        H,
        "两物体沿直线同向滑动6 m和2 m，相对运动不反向，滑动摩擦力恒为5 N，求摩擦生热",
        "20 J",
        "0.020 kJ",
        "30 J",
    ),
    (
        "check_faraday_emf",
        H,
        "10匝线圈每匝磁通量在0.1 s内变化0.2 Wb，平均感应电动势大小",
        "20 V",
        "20000 mV",
        "2 V",
    ),
    (
        "check_fbd_balance",
        H,
        "重100 N的物体受40 N竖直向上拉力，静止于水平面，求支持力",
        "60 N",
        "0.06 kN",
        "100 N",
    ),
    (
        "check_float_sink",
        J,
        "不溶物在水中完全浸没，平均密度等于水，初速为零，忽略其他作用",
        "悬浮",
        "悬浮。",
        "沉底",
    ),
    (
        "check_force_friction_balance",
        J,
        "木块在水平面上受12 N水平拉力，保持静止，求静摩擦力大小",
        "12 N",
        "0.012 kN",
        "0 N",
    ),
    ("check_force_superpos", H, "互相垂直的3 N和4 N两力，求合力大小", "5 N", "5000 mN", "7 N"),
    (
        "check_friction_dir",
        J,
        "传送带向右运动，静止小块刚放上去时滑动摩擦力方向",
        "向右",
        "向右。",
        "向左",
    ),
    (
        "check_friction_regime",
        H,
        "最大静摩擦力10 N，水平拉力6 N，木块保持静止，求摩擦力",
        "6 N",
        "6000 mN",
        "10 N",
    ),
    ("check_gravity_force", J, "质量4 kg，g取9.8 N/kg，求重力", "39.2 N", "39200 mN", "4 kg"),
    (
        "check_heat_efficiency",
        J,
        "热机吸收5 kJ，向外输出1.5 kJ机械功，效率",
        "30%",
        "30.0 %",
        "70%",
    ),
    (
        "check_heater_joule_power",
        J,
        "纯电阻热丝两端电压12 V，电流2 A，通电100 s，求热量",
        "2400 J",
        "2.4 kJ",
        "24 J",
    ),
    (
        "check_hooke_law",
        H,
        "弹簧原长10 cm，现长14 cm，劲度系数100 N/m，在线性范围内求弹力",
        "4 N",
        "4000 mN",
        "14 N",
    ),
    (
        "check_household_wiring",
        J,
        "家庭照明电路中，单极开关应控制灯的哪根线",
        "相线",
        "相线。",
        "中性线",
    ),
    (
        "check_hydrostatic_p",
        J,
        "水密度1000 kg/m³，深0.3 m，g取10 N/kg，求水产生的压强",
        "3000 Pa",
        "3 kPa",
        "300 Pa",
    ),
    (
        "check_impulse_momentum",
        H,
        "沿正向的合力6 N恒定作用2 s，求动量变化",
        "12 N·s",
        "12 kg*m/s",
        "-12 N·s",
    ),
    (
        "check_incline_decomp",
        H,
        "斜面与水平成30°，重40 N，求重力沿斜面的分量大小",
        "20 N",
        "0.02 kN",
        "34.64 N",
    ),
    (
        "check_inelastic_collision",
        H,
        "1 kg滑块以4 m/s撞上静止的3 kg滑块并粘住，水平动量守恒，求共速",
        "1 m/s",
        "3.6 km/h",
        "2 m/s",
    ),
    (
        "check_inertia_balance",
        J,
        "物体速度在低速范围内变大，质量不变，惯性如何变化",
        "不变",
        "不变。",
        "增大",
    ),
    (
        "check_instant_accel",
        H,
        "竖直双球由弹簧相连并静止悬挂，剪断最上方悬线瞬间，下球加速度",
        "0 m/s²",
        "0 m/s^2",
        "9.8 m/s²",
    ),
    (
        "check_instrument_reading",
        J,
        "毫米刻度尺从0量得长度2.4 cm，末端正对刻线，估读到0.01 cm，必须保留末位",
        "2.40 cm",
        "2.40 cm",
        "2.4 cm",
    ),
    (
        "check_joule_heat",
        J,
        "直流电动机绕组电阻2 Ω，电流3 A，通电10 s，求绕组热量",
        "180 J",
        "0.18 kJ",
        "60 J",
    ),
    (
        "check_kinematic_graphs",
        H,
        "速度图像从正4 m/s线性变为负2 m/s，历时3 s，求位移",
        "3 m",
        "300 cm",
        "5 m",
    ),
    (
        "check_kinematic_multi_stage",
        H,
        "先以2 m/s匀速3 s，后同向匀加速2 s，末速6 m/s，求位移",
        "14 m",
        "0.014 km",
        "18 m",
    ),
    (
        "check_lenz_law",
        H,
        "正绕向与正法线满足右手定则，单匝磁通量每秒均匀增加3 Wb，求有向电动势",
        "-3 V",
        "-3000 mV",
        "3 V",
    ),
    (
        "check_lever_arm_perp",
        J,
        "支点到力的作用线垂距20 cm，到作用点距离30 cm，力臂",
        "0.2 m",
        "20 cm",
        "30 cm",
    ),
    (
        "check_lorentz_zero_work",
        H,
        "运动电荷只受静磁场的磁场力，半圈内该力做功",
        "0 J",
        "0 kJ",
        "4 J",
    ),
    (
        "check_magnetic_circle",
        H,
        "速度垂直于磁场，动量大小2 kg·m/s，电荷量大小2 C，磁场2 T，求半径",
        "0.5 m",
        "50 cm",
        "1 m",
    ),
    (
        "check_mass_balance",
        J,
        "左盘为物体，右盘砝码总质量50 g，游码指2 g，求质量",
        "52 g",
        "0.052 kg",
        "48 g",
    ),
    ("check_mech_eff", J, "滑轮组的有用功80 J，克服阻力做额外功20 J，效率", "80%", "80.0%", "125%"),
    ("check_mechanical_wave", H, "周期0.5 s，波长3 m，求波速", "6 m/s", "21.6 km/h", "1.5 m/s"),
    (
        "check_momentum_vector",
        H,
        "向右为正，质量2 kg，从向右3 m/s变为向左1 m/s，动量增量",
        "-8 kg*m/s",
        "-8 N*s",
        "4 N*s",
    ),
    (
        "check_motor_generator",
        J,
        "将电能转化为风扇叶片机械能的是哪种装置",
        "电动机",
        "电动机。",
        "发电机",
    ),
    (
        "check_newton_instant_cut",
        H,
        "两等质量小球由弹簧连接静止竖直悬挂，g取10 m/s²，剪断悬线瞬间上球向下加速度",
        "20 m/s²",
        "20 m/s^2",
        "10 m/s²",
    ),
    (
        "check_newton_third",
        H,
        "向右为正，甲给乙水平向右15 N的力，乙对甲的反作用力",
        "-15 N",
        "-15000 mN",
        "15 N",
    ),
    (
        "check_ohm_correspondence",
        J,
        "定值电阻20 Ω，其两端电压6 V，求电流",
        "0.3 A",
        "300 mA",
        "3 A",
    ),
    ("check_optics_ray_lens", J, "光线与平面镜的夹角为30°，求入射角", "60°", "60 deg", "30°"),
    (
        "check_orbital_mechanics",
        H,
        "忽略卫星质量，比较绕同一中心天体的圆轨道，半径为原来的4倍，周期为原来多少倍",
        "8",
        "8.0",
        "4",
    ),
    (
        "check_phase_change",
        J,
        "同压下冰的熔化过程怎样交换热量",
        "熔化吸热",
        "熔化吸热。",
        "熔化放热",
    ),
    (
        "check_photoelectric",
        H,
        "光子能量3 eV，逸出功2 eV，求光电子最大初动能",
        "1 eV",
        "1.602176634e-19 J",
        "3 eV",
    ),
    (
        "check_plane_mirror",
        J,
        "物体从距平面镜2 m处沿法线向镜面移动0.5 m，求像到镜面的距离",
        "1.5 m",
        "150 cm",
        "3 m",
    ),
    ("check_power_formula", J, "电阻两端电压10 V，电流2 A，求电功率", "20 W", "0.02 kW", "20 kWh"),
    (
        "check_projectile",
        H,
        "水平抛出，初速度5 m/s，飞行0.4 s，不计空气阻力，水平位移",
        "2 m",
        "200 cm",
        "0.8 m",
    ),
    (
        "check_projectile_orbit",
        H,
        "小船在宽60 m的河上以3 m/s静水速率横渡，不限落点，水流沿岸，最短时间",
        "20 s",
        "20000 ms",
        "30 s",
    ),
    (
        "check_pulley_n",
        J,
        "三段绳承重，动滑轮升高0.4 m，忽略伸长，绳端移动距离",
        "1.2 m",
        "120 cm",
        "0.4 m",
    ),
    (
        "check_relative_motion",
        J,
        "两车向东匀速，甲20 m/s，乙15 m/s，甲相对乙速率",
        "5 m/s",
        "18 km/h",
        "35 m/s",
    ),
    (
        "check_rheostat_dir",
        J,
        "滑片接上端接线柱，电阻丝左端接入，滑片向右，接入电阻怎样变化",
        "增大",
        "增大。",
        "减小",
    ),
    ("check_series_parallel_r", J, "6 Ω和3 Ω电阻并联，求等效电阻", "2 Ω", "0.002 kΩ", "9 Ω"),
    ("check_si_dimensions", H, "求与 kg*m/s^2 等价的力的单位", "kg*m/s^2", "N", "kg*m/s"),
    (
        "check_simple_machine_work_eff",
        J,
        "提升重200 N货物1 m，绳端拉力125 N移动2 m，求机械效率",
        "80%",
        "80.0%",
        "160%",
    ),
    (
        "check_solenoid_poles",
        J,
        "面对通电螺线管一端看，电流沿逆时针，判断该端磁极",
        "N极",
        "N 极",
        "S极",
    ),
    (
        "check_solid_liquid_pressure",
        J,
        "敞口容器内水深0.5 m，水密度1000 kg/m³，g取10 N/kg，求底部水压",
        "5 kPa",
        "5000 Pa",
        "500 Pa",
    ),
    ("check_solid_pressure", J, "压力20 N，均匀作用于100 cm²，求压强", "2000 Pa", "2 kPa", "20 Pa"),
    (
        "check_sound_props",
        J,
        "同一音叉外加配重后振动频率变小，音调如何变化",
        "降低",
        "降低。",
        "升高",
    ),
    (
        "check_specific_heat",
        J,
        "1 kg水升温20 ℃，比热容4200 J/(kg·℃)，求吸收热量",
        "84 kJ",
        "84000 J",
        "4200 J",
    ),
    (
        "check_spring_energy",
        H,
        "轻弹簧一端固定，另一端沿轴线由原长拉长20 cm，在线性范围内，劲度系数200 N/m，求弹力对手做的功",
        "-4 J",
        "-0.004 kJ",
        "4 J",
    ),
    (
        "check_symbolic_formula",
        J,
        "与电压电流保持恒定的直流电功公式等价的表达式",
        "U*I*t",
        "t*I*U",
        "U*I/t",
    ),
    (
        "check_thermal_calorimetry",
        J,
        "同质量的水分别为20 ℃和40 ℃，绝热混合后的平衡温度",
        "30 ℃",
        "303.15 K",
        "30 K",
    ),
    (
        "check_thermo_first_law",
        H,
        "气体吸热50 J，对外做功30 J，求内能增量",
        "20 J",
        "0.02 kJ",
        "80 J",
    ),
    (
        "check_thermo_modern",
        H,
        "一定物质的量的理想气体容积不变，热力学温度加倍，初压100 kPa，求末压",
        "200 kPa",
        "200000 Pa",
        "50 kPa",
    ),
    (
        "check_uniform_accel",
        H,
        "初速度2 m/s，加速度3 m/s²，沿同一正方向运动2 s，末速度",
        "8 m/s",
        "28.8 km/h",
        "6 m/s",
    ),
    (
        "check_uniform_efield",
        H,
        "匀强电场中沿场强前进20 cm，场强100 V/m，电势降低多少",
        "20 V",
        "20000 mV",
        "500 V",
    ),
    (
        "check_vector_sign",
        H,
        "向右为正，初速向右5 m/s，末速向左3 m/s，求速度变化量",
        "-8 m/s",
        "-28.8 km/h",
        "8 m/s",
    ),
    (
        "check_vehicle_startup",
        H,
        "恒功率牵引40 kW，阻力恒为2000 N，沿水平直线运动的最大稳定速率",
        "20 m/s",
        "72 km/h",
        "80 m/s",
    ),
    (
        "check_vertical_circle",
        H,
        "轻绳长0.9 m，g取10 m/s²，竖直圆周最高点绳恰好不松的速率",
        "3 m/s",
        "300 cm/s",
        "0 m/s",
    ),
    (
        "check_wave_optics_multi",
        H,
        "近轴双缝，缝距0.5 mm，屏距2 m，波长600 nm，求亮纹间距",
        "2.4 mm",
        "0.24 cm",
        "1.2 mm",
    ),
    ("check_work_dot", H, "恒力10 N，与位移成60°，位移大小2 m，做功", "10 J", "0.01 kJ", "20 J"),
    (
        "check_work_energy_thm",
        H,
        "质量2 kg，速度大小从3 m/s减到1 m/s，求合外力总功",
        "-8 J",
        "-0.008 kJ",
        "8 J",
    ),
    ("check_work_two_cond", J, "提着箱子水平匀速行走，竖直向上的提力做功", "0 J", "0 kJ", "10 J"),
    (
        "check_buoyancy_float_sink",
        J,
        "木块漂浮时质量为300 g，g取10 N/kg，浮力",
        "3 N",
        "3000 mN",
        "6 N",
    ),
    (
        "check_circuit_fault_tree",
        J,
        "只有某支路断路，其余分支共通过0.3 A，求断开支路电流",
        "0 A",
        "0 mA",
        "0.3 A",
    ),
    (
        "check_dynamic_circuit_rheostat",
        J,
        "电源6 V，10 Ω电阻串联变阻器，接入电阻调至5 Ω，求电流",
        "0.4 A",
        "400 mA",
        "0.6 A",
    ),
    (
        "check_electromagnetism_rules",
        J,
        "理想发电机输入机械功500 J，无损耗，输出电能",
        "500 J",
        "0.5 kJ",
        "0 J",
    ),
    (
        "check_instrument_reading",
        J,
        "指针对应小量程的0.4 A，若接5倍量程，求读数",
        "2 A",
        "2000 mA",
        "0.4 A",
    ),
    (
        "check_thermal_calorimetry",
        J,
        "单缸四冲程发动机曲轴每秒转60圈，10 s内做功次数",
        "300",
        "300.0",
        "600",
    ),
)


def test_every_registered_physics_redline_and_checker_has_a_case():
    observed = {
        rule: set(subjects).intersection(SUBJECTS)
        for rule, subjects, _, _ in inv.SUBJECT_REDLINE_RULES
        if set(subjects).intersection(SUBJECTS)
    }
    expected = {rule: set(units) for rule, units, *_ in REDLINES}
    assert len(expected) == len(REDLINES)
    assert expected == observed
    # A removed rule cannot disappear quietly along with its test vector.
    assert Counter(s for ss in expected.values() for s in ss) == {J: 30, H: 50}
    assert sum(ss == {J, H} for ss in expected.values()) == 13
    assert {name for name, *_ in CHECKER_CASES} == set(physics.PHYSICS_CHECKER_NAMES)
    assert len(physics.PHYSICS_CHECKER_NAMES) == 96


@pytest.mark.parametrize(
    "rule,subject,unit,wrong,right,contrast",
    [
        pytest.param(rule, s, f"{s}.u{u:02d}", bad, good, limit, id=f"{s}-{rule}")
        for rule, units, bad, good, limit in REDLINES
        for s, u in units.items()
    ],
)
def test_physics_redline_in_context(rule, subject, unit, wrong, right, contrast):
    def hits(text):
        return inv.check_inv6_cross_unit_and_redlines(
            [("statement", text)], subject_id=subject, unit_id=unit, item_id=rule
        )

    flags = hits(wrong)
    assert any(
        v.invariant == "INV-6" and v.code == rule and v.severity == "critical" for v in flags
    ), (wrong, flags)
    assert not hits(right), right
    assert not hits(contrast), contrast


@pytest.mark.parametrize(
    "checker,subject,question,expected,equivalent,wrong",
    [pytest.param(*case, id=f"{case[1]}-{case[0]}-{i}") for i, case in enumerate(CHECKER_CASES)],
)
def test_physics_checker_and_dispatch(checker, subject, question, expected, equivalent, wrong):
    params = dict(subject_id=subject, checker=checker, question=question)
    if checker == "check_thermal_calorimetry" and "混合" in question:
        params["quantity_kind"] = "temp_point"
    for answer, correct in [(equivalent, True), (wrong, False)]:
        direct = physics.verify_physics_answer(expected, answer, **params)
        routed = dispatch_stem_answer(expected, answer, verifier_plugin="physics", **params)
        for result in (direct, routed):
            assert result is not None and result.passed is correct, (question, answer, result)
            if not correct:
                assert result.misconception_code in MISCONCEPTION_TAXONOMY
                assert result.misconception_code.startswith(subject[0] + "p_")


@cache
def records(subject, section):
    stem = subject + ("_part01" if section == "variants" else "")
    path = ATLAS / "offline_packs" / section / f"{stem}.jsonl.gz"
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        return tuple(json.loads(line) for line in stream)


@cache
def bank(subject):
    return {
        row["sub_kc_id"]: row
        for path in sorted((ATLAS / "banks" / subject).glob("u*.json"))
        for row in json.loads(path.read_text(encoding="utf-8"))["specs"]
    }


def _codes(flags):
    return {f.code for f in flags if f.severity in {"high", "critical"}}


@pytest.mark.parametrize("subject", SUBJECTS)
def test_known_bad_inputs_cannot_pass_the_frozen_invariants(subject, tmp_path):
    kid = f"{subject}.u01.t01.s2"
    spec = get_atlas_registry().get_sub_kc_bank_spec(kid, seed=0)
    assert spec and spec.reference_solver
    for gate in ("INV-1", "INV-2", "INV-3", "INV-3a", "INV-3b", "INV-4", "INV-5", "INV-6", "INV-7"):
        assert not inv.is_invariant_exempt(gate, subject)

    # Change the rendered answer without changing the data from which it was calculated.
    assert not inv.check_inv1_independent_solver(spec, require_independent_solver=True)
    corrupted = spec.model_copy(update={"final_answer": "-137 m"})
    assert "solver_answer_mismatch" in _codes(
        inv.check_inv1_independent_solver(corrupted, require_independent_solver=True)
    )
    assert not inv.check_inv2_conservation(spec)
    assert "physics_si_dim_mismatch" in _codes(
        inv.check_inv2_conservation(spec.model_copy(update={"final_answer": "6 s"}))
    )

    context = dict(subject_id=subject, item_id=kid)
    assert "derived_non_gcd_floordiv" in _codes(inv.audit_derived_ast({"v": "s // t"}, **context))
    pool = {"params": {"s": [1, 2], "t": [0, 2]}, "derived": {"v": "s/t"}}
    flags, n, _ = inv.audit_variant_pool_cartesian(pool, **context)
    assert n == 4 and "derived_cartesian_crash" in _codes(flags)
    assert inv.audit_variant_pool_cartesian({**pool, "constraint": "t>0"}, **context) == ([], 4, 2)

    text = [("constant", "已知普朗克常量与入射光频率，求光子能量。")]
    assert not inv.check_inv4_statutory_constants(text, params={"h": 6.62607015e-34}, **context)
    assert "wrong_planck_constant_param" in _codes(
        inv.check_inv4_statutory_constants(text, params={"h": 6}, **context)
    )
    assert not inv.check_inv5_spec(spec)
    bad = spec.model_copy(
        update={"final_answer": "A", "final_options": [{"text": "0.50"}, {"text": "1/2"}]}
    )
    assert {"bare_letter_final_answer", "final_options_collision"} <= _codes(
        inv.check_inv5_spec(bad)
    )
    assert "unresolved_placeholder" in _codes(
        inv.check_text_gibberish_and_placeholders(
            [("step", "长度为 {distance_cm} cm。")], **context
        )
    )
    assert "cross_unit_keyword_leak" in _codes(
        inv.check_inv6_cross_unit_and_redlines(
            [("stem", "本节仅讨论电磁感应。")], unit_id=f"{subject}.u01", **context
        )
    )

    assert not inv.check_inv7_source_slices(subjects=(subject,))
    damaged = dict(records(subject, "source_slices")[0], book_id="epmc_physics_injected")
    with gzip.open(tmp_path / f"{subject}.jsonl.gz", "wt", encoding="utf-8") as stream:
        stream.write(json.dumps(damaged) + "\n")
    assert "forbidden_external_book_id" in _codes(
        inv.check_inv7_source_slices(tmp_path, subjects=(subject,))
    )


def _display(text):
    """统一数学排版，保留正负号、大小写、物理单位及幂。"""
    value = _plain(text).replace(r"\cdot", "·").replace("kWh", "kW·h")
    value = value.replace("℃", "°C").replace(r"^\circ", "°").replace(r"\%", "%")
    value = value.replace("⁻¹", "^-1").replace("⁻^3", "^-3")
    return re.sub(r"(\d+(?:\.\d+)?)\\times10\^([+-]?\d+)", r"\1e\2", value)


def _assert_method(step, tag):
    # 展示范例时，运行时会另附参考结果，方法行要解释如何求解。
    method = step["action_zh"]
    if step["answer_type"] == "choice":
        lines = [step["why_zh"], step["prompt_zh"], *step["options"].values()]
        lines.extend(h["prompt_zh"] for h in step["hints"])
        assert _plain(method) and _plain(method) not in {_plain(x) for x in lines}, (tag, method)
        return
    unit = step.get("unit_suffix")
    if not unit:
        return
    suffix = _display("°" if unit == "deg" else unit)
    for line in (method, step["hints"][2]["prompt_zh"]):
        value = _display(line)
        assert suffix in value, (tag, suffix, line)
        if step["answer_type"] == "numeric":
            target = _display(step["expected_answer"])
            expected = Decimal(target.removesuffix(suffix))
            matches = re.findall(
                r"(?<![\d.+-])([-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?)"
                + re.escape(suffix)
                + r"(?![a-zA-Z0-9μΩ/^·])",
                value,
            )
            assert expected in map(Decimal, matches), (tag, expected, suffix, value)


@pytest.mark.parametrize(
    "answer,unit,worked,incorrect",
    [
        (
            "-3",
            "m/s",
            r"终点速度为 $-3\,\text{m/s}$。",
            ["3 m/s", "−3 m/s²", "−3 cm/s", "−3.1 m/s", "−13 m/s"],
        ),
        (
            "2.5e+22",
            "m⁻³",
            r"$2.5\times10^{22}$ m⁻³",
            [r"$2.5\times10^{23}$ m⁻³", "2.5e22 m³", "2.5e22 m^-32"],
        ),
        ("1.2", "A", "电流为 1.20 A。", ["先换成 A，电流约为 1.2。", "1.2 mA", "−1.2 A"]),
        ("0.4", "°C", r"$0.4\,^\circ\text{C}$", ["0.4 °C/格", "4 ℃", "−0.4 ℃"]),
    ],
)
def test_worked_value_requires_sign_scale_and_unit(answer, unit, worked, incorrect):
    step = dict(
        answer_type="numeric",
        unit_suffix=unit,
        expected_answer=answer,
        action_zh=worked,
        hints=[{}, {}, {"prompt_zh": worked}],
    )
    _assert_method(step, answer)
    for line in incorrect:
        with pytest.raises(AssertionError):
            _assert_method({**step, "action_zh": line}, line)
        with pytest.raises(AssertionError):
            _assert_method({**step, "hints": [{}, {}, {"prompt_zh": line}]}, line)


def test_choice_method_cannot_copy_hint_prompt_reason_or_answer():
    step = next(_boss_cases(J, "u11.boss05"))["steps"][2]
    _assert_method(step, "发热量相同")
    for line in (step["prompt_zh"], step["why_zh"], _response(step), step["hints"][1]["prompt_zh"]):
        with pytest.raises(AssertionError):
            _assert_method({**step, "action_zh": f" {line} "}, line)


def _specs(subject):
    for identifier, row in bank(subject).items():
        yield "main", identifier, row
    if subject == H:
        for row in records(subject, "variants"):
            yield "variant", row["sub_kc_id"] + "#" + row["variant_family"], row["spec"]
    for row in records(subject, "boss"):
        yield "boss", row["boss_id"], row["spec"]


def _cases(row):
    pool = row["variant_pool"]
    count = (
        len(pool)
        if isinstance(pool, list)
        else (
            len(pool.get("scenarios") or [{}])
            * math.prod(len(p) for p in (pool.get("params") or {}).values() if isinstance(p, list))
        )
    )
    envs, total, valid, errors = _enumerate_full_variant_envs(pool)
    assert not errors, (row["problem_id"], errors)
    assert total == count and 0 < len(envs) == valid <= total
    fields = ("stem_zh_template", "final_answer_template", "eedi_choices", "final_options", "steps")
    base = {k: row[k] for k in fields if k in row}
    for index, (params, raw, ok, error) in enumerate(envs):
        assert ok and not error, (row["problem_id"], index, error)
        chosen = {k: params[k] for k in fields[:2] if k in params}
        rendered = AtlasRegistry._format_bank_nested({**base, **chosen}, params, raw)
        yield index, rendered, raw
    yield -1, row["unseen_transfer"], {}


def _plain(text):
    # Keep signs, letter case, multiplication and exponents. U+2212 is a minus.
    value = re.sub(r"[{}$\s“”]|\\(?:mathrm|text|left|right)|\\[,; ]", "", str(text))
    return (
        value.strip("。，：")
        .replace("−", "-")
        .replace(r"\Omega", "Ω")
        .replace("²", "^2")
        .replace("³", "^3")
        .replace("*", "·")
    )


def _response(step):
    key = step["expected_answer"]
    return step["options"][key] if step["answer_type"] == "choice" else str(key)


def _final(row):
    return row.get("final_answer") or row["final_answer_template"]


def _texts(options):
    return [x.get("text") or x["text_zh"] for x in options]


def _choice_set(texts, tag):
    normalized = [_plain(t) for t in texts]
    assert all(normalized) and len(normalized) == len(set(normalized)), (tag, texts)
    for a, b in combinations(texts, 2):
        assert not inv.options_equivalent(a, b), (tag, a, b)


def _check_options(row, tag, *, rendered):
    final = _final(row)
    assert final and not inv.is_bare_letter_answer(final), tag
    if "expected_answer" in row:
        assert _plain(row["expected_answer"]) == _plain(final), tag
    for field in ("eedi_choices", "final_options"):
        opts = row.get(field)
        if opts:
            vals = _texts(opts)
            _choice_set(vals, tag)
            assert len({o.get("key", o.get("answer_value")) for o in opts}) == len(opts), tag
            (good,) = [i for i, o in enumerate(opts) if str(o.get("is_correct")).lower() == "true"]
            if rendered:
                assert _plain(vals[good]) == _plain(final), (tag, vals, final)
                assert not detect_option_spoiler_leak(vals, good, lang="zh"), (tag, vals)
    for step in row["steps"]:
        if step["answer_type"] == "choice":
            opts = step["options"]
            assert step["expected_answer"] in opts, (tag, opts)
            assert set(opts) - {step["expected_answer"]} == set(
                step["distractor_misconceptions"]
            ), tag
            _choice_set(list(opts.values()), tag)
            if rendered:
                assert not detect_option_spoiler_leak(
                    list(opts.values()), list(opts).index(step["expected_answer"]), lang="zh"
                ), tag


def _check_support(step, tag):
    first, second, third = step["hints"]
    assert [(h["level"], h["kind"]) for h in step["hints"]] == [
        (1, "text_hint"),
        (2, "sub_scaffold"),
        (3, "worked_step"),
    ], tag
    _assert_method(step, tag)
    correct = _plain(_response(step))
    assert correct and correct in _plain(third["prompt_zh"]), (tag, correct, third)
    early = _plain(first["prompt_zh"] + second["prompt_zh"])
    assert len(correct) == 1 or correct not in early, (tag, correct, early)
    sub = _plain(second["sub_expected"])
    assert sub and sub != correct, (tag, correct, second)
    if second["sub_answer_type"] == "choice":
        selections = second["sub_options"]
        _choice_set(selections, tag)
        assert second["sub_expected"] in selections, tag
    if step["answer_type"] == "choice" and len(sub) >= 2 and sub in correct:
        assert any(
            sub in _plain(v) for k, v in step["options"].items() if k != step["expected_answer"]
        ), (tag, correct, sub)


def _check_final(row, tag):
    final = _plain(_final(row))
    step = next(
        (s for s in reversed(row["steps"]) if s.get("step_id") != "s_matrix_blank"),
        row["steps"][-1],
    )
    value = _plain(_response(step))
    unit = _plain(step.get("unit_suffix") or "")
    if step["answer_type"] == "choice":
        assert value == final, (tag, value, final)
    elif "只填次数" in step["prompt_zh"]:
        assert final == value + "次", (tag, value, final)
    else:
        assert final in {value, value + unit}, (tag, value, unit, final)


@pytest.mark.parametrize(
    "subject,minimum",
    [
        (J, {"main": 3682, "main_ut": 380, "boss": 450, "boss_ut": 95}),
        (
            H,
            {
                "main": 5298,
                "main_ut": 435,
                "variant": 10493,
                "variant_ut": 859,
                "boss": 785,
                "boss_ut": 115,
            },
        ),
    ],
)
def test_physics_cartesian_prompts_answers_options_and_scaffolds(subject, minimum):
    """每个合法实例和每个迁移题都要有不同的题干及一致的选项、答案、末步和提示。"""
    counts = Counter()
    stems = {}
    for layer, kid, spec in _specs(subject):
        _check_options(spec, kid, rendered=False)
        for i, row, _ in _cases(spec):
            tag = (kid, i)
            counts[layer + ("_ut" if i < 0 else "")] += 1
            stem = _plain(row.get("stem_zh") or row["stem_zh_template"])
            assert stem and stem not in stems, (tag, stems.get(stem), stem)
            stems[stem] = tag
            _check_options(row, tag, rendered=True)
            _check_final(row, tag)
            methods = [_plain(t["action_zh"]) for t in row["steps"]]
            assert all(methods) and len(set(methods)) == len(methods), (tag, methods)
            for step in row["steps"]:
                _check_support(step, (kid, i, step["step_id"]))
    assert counts >= Counter(minimum), counts


@cache
def _binding(kid):
    return get_atlas_registry().get_kc(kid).verifier_binding


def _grade(step, subject, answer):
    binding = _binding(step["kc_id"])
    return _grade_step_answer(
        expected_answer=str(step["expected_answer"]),
        user_answer=str(answer),
        answer_type=step["answer_type"],
        options=step.get("options") or {},
        distractor_misconceptions=step["distractor_misconceptions"],
        step_checker=step.get("checker") or "",
        kc_default_checker=binding["checker"],
        kc_default_plugin=binding["plugin"],
        subject_id=subject,
        prompt_zh=step["prompt_zh"],
        language="zh",
        quantity_kind=step.get("quantity_kind") or "default",
        enforce_target_unit=step.get("enforce_target_unit", False),
        unit_suffix=step.get("unit_suffix"),
    )


@cache
def _followup(kid, step_id, code):
    route = tutor.match_prebaked_reply(kid, step_id=step_id, misconception_code=code)
    branch = tutor.get_misconception_branch(kid, code)
    assert route and route["kind"] == "misconception" and branch, (kid, step_id, code)
    assert route["text"] == branch["socratic_zh"] and route["text"].strip()
    return _plain(route["text"])


@pytest.mark.parametrize("subject", SUBJECTS)
def test_physics_all_step_grades_and_targeted_followups(subject):
    for _, name, spec in _specs(subject):
        for i, row, _ in _cases(spec):
            for step in row["steps"]:
                opts = step.get("options") or {}
                ans = step["expected_answer"]
                tag = (name, i, step["step_id"])
                for value in {ans, _response(step)}:
                    result = _grade(step, subject, value)
                    assert result.is_correct, (tag, value, result)
                if step.get("step_id") == "s_matrix_blank":
                    continue
                wrongs = step["distractor_misconceptions"]
                assert wrongs and ans not in wrongs, tag
                for key, code in wrongs.items():
                    for value in {key, opts.get(key, key)}:
                        result = _grade(step, subject, value)
                        assert not result.is_correct, (tag, value, result)
                        assert result.misconception_code == code, (tag, value, code, result)
                    for kid in {spec["sub_kc_id"], step["kc_id"]}:
                        tip = _followup(kid, step["step_id"], code)
                        if step["answer_type"] == "choice":
                            body = _plain(_response(step))
                            assert len(body) == 1 or body not in tip, (tag, body, tip)


def _bank_cases(subject, suffix):
    for i, row, raw in _cases(bank(subject)[f"{subject}.{suffix}"]):
        if i >= 0:
            yield row, raw


def _boss_cases(subject, suffix):
    (boss,) = [b for b in records(subject, "boss") if b["boss_id"] == f"{subject}.{suffix}"]
    for i, row, _ in _cases(boss["spec"]):
        if i >= 0:
            yield row


def _values(row):
    return [_response(t) for t in row["steps"]]


def _numbers(row):
    return [Fraction(str(v).split()[0]) for v in _values(row)]


def test_ruler_origin_and_reading_precision():
    for row, p in _bank_cases(J, "u01.t01.s2"):
        cm, mm = _numbers(row)
        assert mm + p["start_cm"] * 10 == p["end_cm"] * 10 + p["extra_mm"]
        assert cm * 10 == mm
        assert "估读" in row["stem_zh_template"]
    transfer = bank(J)["j_phys.u01.t01.s2"]["unseen_transfer"]
    # Midpoint at 143.5 mm minus an origin at 20.0 mm. The last digit is estimated.
    midpoint = (143 + 144) / 2
    assert f"{(midpoint - 20) / 10:.2f}cm" == _plain(_final(transfer))


def test_stationary_and_moving_echo_return_to_the_receiver():
    for row, p in _bank_cases(J, "u02.t05.s1"):
        both, distance = _numbers(row)
        assert both == 2 * distance == p["vsound"] * Fraction(str(p["t_s"]))
    for row, p in _bank_cases(J, "u02.t05.s3"):
        total, start = _numbers(row)
        remaining = start - p["v_car"] * p["t_s"]
        assert remaining > 0 and start + remaining == 340 * p["t_s"]
        assert total == start * 2


def test_temperature_point_change_and_specific_heat():
    for row, p in _bank_cases(J, "u03.t01.s2"):
        initial, final = _numbers(row)
        assert initial == -p["below"]
        assert final - initial == p["rise"]
    for row, p in _bank_cases(J, "u09.t04.s1"):
        delta, heat = _numbers(row)
        assert p["t0"] + heat / (4200 * p["m_kg"]) == p["t_fin"]
        assert heat / p["m_kg"] == 4200 * delta
    transfer = bank(J)["j_phys.u09.t04.s1"]["unseen_transfer"]
    assert 2 * 2100 * 30 == 126000 and "50" in _values(transfer)[0]
    assert _plain(_final(transfer)) == r"1.26\times10^5J"


def test_converging_lens_five_regimes_including_focal_plane():
    regimes = set()
    for row, _ in _bank_cases(J, "u04.t08.s2"):
        obj = row["stem_zh_template"]
        f, u = map(int, re.findall(r"[fu]\s*=\s*(\d+)", obj))
        answer = _plain(_final(row))
        if u == f:
            regimes.add("parallel")
            assert "平行" in answer and "有限距离" in answer and "v=" not in answer
        else:
            # An axial ray and a parallel paraxial ray from a point at height 1.
            v = Fraction(1, 1) / (Fraction(1, f) - Fraction(1, u))
            height = 1 - v / f
            assert height == -v / u
            size = "等大" if abs(height) == 1 else "缩小" if abs(height) < 1 else "放大"
            kind = "倒立" if height < 0 else "正立"
            regimes.add((size, kind))
            assert size in answer and kind in answer
            assert ("虚像" if v < 0 else "实像") in answer
    assert len(regimes) == 5


def test_mass_scales_and_static_friction_response():
    for row, p in _bank_cases(J, "u05.t01.s2"):
        first, total = _numbers(row)
        assert first * 1000 == p["m_g"] and (total - first) / 1000 == p["m_t"]
    for row, p in _bank_cases(J, "u06.t09.s2"):
        first, second = _numbers(row)
        assert first == p["f1"] and second - first == p["df"]
        assert "静止" in row["stem_zh_template"]


def test_buoyancy_partial_submersion_and_hydrometer_spacing():
    for row, p in _bank_cases(J, "u07.t08.s2"):
        full, partial, pull = _numbers(row)
        weight = Fraction(p["g_n"])
        assert 0 < Fraction(p["f1"]) < weight
        assert full + Fraction(p["f1"]) == weight
        assert partial == full * Fraction(p["ratio_str"]) and pull + partial == weight
    for row, p in _bank_cases(J, "u07.t13.s2"):
        mass, area = Fraction(p["m_g"]), Fraction(p["s_cm2"])
        height = Fraction(_values(row)[1].split()[0])
        assert mass == height * area  # density of water = 1 g/cm³

        def separation(m, s):
            return m / s * (1 / Fraction("0.8") - 1 / Fraction("1.0"))

        assert separation(mass, area / 2) == separation(2 * mass, area) > separation(mass, area)
        assert all(word in _final(row) for word in ("更细", "增加配重", "自由漂浮"))
    transfer = bank(J)["j_phys.u07.t13.s2"]["unseen_transfer"]
    volume = Fraction("3.2") / Fraction("0.80")
    assert _values(transfer)[:2] == [f"{volume} cm^3", f"{volume / Fraction('0.40')} cm"]


def test_four_stroke_engine_and_thermal_balance():
    for row, p in _bank_cases(J, "u09.t06.s2"):
        rotations, power_strokes = _numbers(row)
        assert 60 * rotations == 120 * power_strokes == p["rpm"]
    for row in _boss_cases(J, "u09.boss05"):
        stem = row["stem_zh_template"]
        grams = int(re.search(r"消耗 (\d+) g", stem)[1])
        hot = int(re.search(r"升至 (\d+) ℃", stem)[1])
        phase, heat, temperature = _values(row)
        q = Fraction(heat.split()[0])
        mixed = Fraction(temperature.split()[0])
        assert "压缩" in phase and "机械能转为气体内能" in phase
        assert q * 5 == 40 * grams and heat.endswith(" kJ")
        capacity = q / (hot - 20)
        assert 15 < mixed < hot and capacity * (hot - mixed) == 2 * capacity * (mixed - 15)
        assert temperature.endswith(" ℃")


def test_circuit_node_current_power_and_rounding():
    for row, p in _bank_cases(J, "u10.t10.s2"):
        conductance, resistance = _numbers(row)
        # At 1 V the total current equals the sum of both branch currents.
        assert conductance == 1 / resistance == 1 / Fraction(p["r1"]) + 1 / Fraction(p["r2"])
    for row, p in _bank_cases(J, "u10.t12.s1"):
        current, voltage = _numbers(row)
        exact = Fraction(p["U"], p["R1"] + p["Rr"])
        assert current == round(exact, 2)
        assert voltage == round(p["U"] - exact * p["Rr"], 2)
    for row, p in _bank_cases(J, "u11.t07.s2"):
        first, second = _numbers(row)
        assert p["P_hi"] * first == p["P_lo"] * (first + second) == 220**2
    for row, p in _bank_cases(J, "u11.t08.s2"):
        power, heat = _numbers(row)
        volts = p["R_ohm"] * p["I_A"]
        charge = p["I_A"] * p["t_s"]
        assert volts * charge == heat == power * p["t_s"]


def test_comparable_measurements_are_required_for_averaging():
    lamp, fixed, curve, cold = [r for r, _ in _bank_cases(J, "u10.t11.s2")]

    def resistances(row):
        return [Fraction(v) for v in re.findall(r"(\d+\.\d+)\\ \\Omega", row["stem_zh_template"])]

    for row in (lamp, fixed):
        a, b, c, mean = resistances(row)
        assert a + b + c == 3 * mean
    a, b, c, _ = resistances(lamp)
    assert 1 / a < 2 / b < Fraction("2.5") / c and a < b < c
    assert "不合理" in _final(lamp) and "分别" in _final(lamp)
    assert "随机误差" in _final(fixed) and "不合理" not in _final(fixed)
    assert "电阻增大" in _final(curve)
    assert "小于" in _final(cold) and "绝不为" in _final(cold)


@cache
def _senior_specs(suffix):
    kid = f"{H}.{suffix}"
    found = {
        r["variant_family"]: r["spec"] for r in records(H, "variants") if r["sub_kc_id"] == kid
    }
    return [bank(H)[kid], found["context_transfer"], found["conceptual_trap_exam_twist"]]


def _senior_rows(suffix):
    for spec in _senior_specs(suffix):
        for i, row, p in _cases(spec):
            if i >= 0:
                yield row, p


def _six_significant(actual, exact):
    assert float(actual) == float(format(float(exact), ".6g"))


def test_direction_reversal_and_distance():
    intervals = set()
    for row, p in _senior_rows("u01.t01.s2"):
        path, magnitude = _numbers(row)
        legs = [p["x1"], p["x2"] - p["x1"]]
        assert p["t1"] < p["t2"] < p["t3"] and legs[0] > 0 > legs[1]
        assert path == sum(map(abs, legs)) and magnitude == abs(sum(legs))
        intervals.add(p["x2"] > 0)
    assert intervals == {False, True}


def test_hemisphere_tension_and_unilateral_contact():
    for row, p in _senior_rows("u02.t10.s3"):
        radius, h, length, weight = (p[x] for x in ("R", "H", "L", "G"))
        y = Fraction(h * h + radius * radius - length * length, 2 * h)
        assert 0 < y < radius and h * y >= radius**2
        x = math.sqrt(radius**2 - y**2)
        normal, tension = map(float, _numbers(row))
        assert normal > 0 and tension > 0
        # Independent force balance at the actual contact, including the horizontal components.
        assert abs(x * (normal / radius - tension / length)) < weight * 1e-5
        assert normal * y / radius + tension * (h - y) / length == pytest.approx(weight, rel=1e-5)


def test_acceleration_force_intercept_and_relative_work():
    for row, p in _senior_rows("u03.t02.s3"):
        slope, intercept = _numbers(row)
        friction = 10 * p["M"] * Fraction(str(p["mu"]))
        for force in (0, friction, 2 * friction):
            assert p["M"] * slope * (force - intercept) == force - friction
    for row, p in _senior_rows("u03.t10.s3"):
        time, slip = _numbers(row)
        speed = p["vv0"]
        friction = 10 * Fraction(str(p["vmu"]))
        common = friction * time
        assert 2 * common == speed
        assert 2 * friction * slip == speed**2 - 2 * common**2


def test_co_motion_until_static_limit_and_vertical_circle():
    limits = set()
    for row, p in _senior_rows("u03.t10.s4"):
        deceleration, speed = _numbers(row)
        mu = Fraction(str(p["mu"]))
        assert 3 * p["m"] * deceleration == 30 * mu * p["m"]
        assert deceleration <= 5
        limits.add(deceleration == 5)
        _six_significant(speed, math.sqrt(p["v0"] ** 2 - 2 * deceleration * p["x"]))
    assert limits == {False, True}
    tensions = set()
    for row, p in _senior_rows("u04.t08.s2"):
        net, extra = _numbers(row)
        assert extra >= 0 and net == 10 * p["m"] + extra
        assert net * p["R"] == p["m"] * p["v"] ** 2
        tensions.add(extra == 0)
    assert tensions == {False, True}


def test_micrometer_half_turn_and_zero_correction():
    states = set()
    for row, p in _senior_rows("u07.t02.s3"):
        assert "螺旋测微器" in row["stem_zh_template"]
        fixed, diameter = _numbers(row)
        seen = p["seen"] == "已露出"
        states.add(seen)
        assert fixed == p["vmm"] + Fraction(int(seen), 2)
        divisions = Fraction(str(p["vdiv"]))
        assert divisions == Fraction(p["div_read"]) and 0 <= divisions < 50
        assert diameter == fixed + divisions / 100
        assert re.fullmatch(r"\d+\.\d{3}", _values(row)[1])
    assert states == {False, True}
    transfer = bank(H)["h_phys.u07.t02.s3"]["unseen_transfer"]
    reading, corrected = _numbers(transfer)
    assert reading - corrected == Fraction("0.012")


def test_meter_loading_exact_error_on_both_sides_of_the_crossover():
    for spec in _senior_specs("u07.t04.s2"):
        cases = set()
        for i, row, p in _cases(spec):
            if i < 0:
                continue
            sc = p["sc"]
            if "ΔU" in sc:
                du, di = map(int, re.findall(r"\d+", sc))
                # Compare relative errors with the voltage across the device held at 1 V.
                actual = Fraction(1000000, 100 - di)
                inside = actual * (1000 + du) / 1000 - actual
                outside = Fraction(1000000, 100) - actual
            else:
                ohms = [int(x) for x in re.findall(r"(\d+)\s*Ω", sc)]
                if "均为" in sc:
                    ohms.insert(1, ohms[0])
                ra, rv, rx = ohms
                inside = ra
                outside = 1 / (Fraction(1, rv) + Fraction(1, rx)) - rx
            assert inside > 0 > outside
            if inside == -outside:
                cases.add("tie")
                assert re.search("相同|相等|一样大", _final(row))
            else:
                better = "内接" if inside < -outside else "外接"
                cases.add(better)
                assert _final(row).startswith(better)
        assert cases == {"tie", "内接", "外接"}


def test_collision_ranges_require_separation_and_energy_checks():
    for spec in _senior_specs("u08.t05.s2"):
        regimes = set()
        for i, row, p in _cases(spec):
            if i < 0:
                continue
            m, n, pre, post = (p[x] for x in ("m1", "m2", "l_op", "l_om"))
            previous, target = _numbers(row)
            assert previous == m * pre == m * post + n * target
            restitution = (target - post) / pre
            loss = m * (pre**2 - post**2) - n * target**2
            if restitution < 0:
                verdict = "不满足分离条件"
            elif restitution == 0:
                verdict = "完全非弹性"
            elif restitution < 1:
                assert loss > 0
                verdict = "总动能减小"
            elif restitution == 1:
                assert loss == 0
                verdict = "弹性正碰"
            else:
                assert loss < 0
                verdict = "额外能量"
            regimes.add(verdict)
            assert verdict in row["steps"][-1]["hints"][-1]["prompt_zh"]
        assert len(regimes) == 5


def test_person_and_platform_move_in_opposite_directions():
    relations = set()
    for row, p in _senior_rows("u08.t08.s2"):
        person, platform = map(float, _numbers(row))
        assert min(person, platform) > 0
        assert person + platform == pytest.approx(p["L"], rel=5e-6)
        assert person * p["m"] == pytest.approx(platform * p["M"], rel=1e-5)
        relations.add(Fraction(p["M"], p["m"]))
    assert {1, 2} <= relations


def _given_numbers(row):
    return [Fraction(x) for x in re.findall(r"\d+(?:\.\d+)?", row["stem_zh_template"])]


def test_sticking_precedes_contact_with_the_wall_spring():
    _, spec, _ = _senior_specs("u08.t07.s4")
    for i, row, p in _cases(spec):
        if i >= 0:
            assert "粘在一起" in row["stem_zh_template"] and "墙" in row["stem_zh_template"]
            speed = int(re.search(r"速率(\d+)", p["sc"])[1])
            kinetic_before = Fraction(speed**2, 2)
            shared_speed = Fraction(speed, 2)
            loss = 2 * Fraction(1, 2) * shared_speed**2
            assert Fraction(_final(row).split()[0]) == kinetic_before - loss


def test_apparent_depth_in_paraxial_limit():
    _, spec, _ = _senior_specs("u09.t07.s2")
    for i, row, _ in _cases(spec):
        if i >= 0:
            assert "近法线" in row["stem_zh_template"]
            index, depth = _given_numbers(row)
            # Keep the same point on the interface and compare the two ray slopes.
            slope = 1e-5
            emergent = math.asin(float(index) * math.sin(math.atan(slope)))
            apparent = float(depth) * slope / math.tan(emergent)
            assert float(_final(row).split()[0]) == pytest.approx(apparent, rel=1e-8)


def test_velocity_selector_and_tangency_at_a_field_boundary():
    exits = set()
    for row in _boss_cases(H, "u10.boss03"):
        e, selector, width, magnet, q_m = _given_numbers(row)
        forces, v, r, side = _values(row)
        assert "电场力向下" in forces and "磁场力向上" in forces
        speed, radius = Fraction(v.split()[0]), Fraction(r.split()[0])
        assert speed * selector == e and speed**2 / radius == q_m * speed * magnet
        assert side == ("右边界" if radius > width else "左边界")
        exits.add((radius == width, side))
    assert exits == {(False, "左边界"), (True, "左边界"), (False, "右边界")}


def test_flux_linkage_lenz_polarity_and_instrument_range():
    states = set()
    for row in _boss_cases(H, "u10.boss08"):
        t, start, end, turns, r, limit = _given_numbers(row)
        assert start > end and "超量程不得接入" in row["stem_zh_template"]
        inward = "各匝向纸内" in row["stem_zh_template"]
        wiring, field, result = _values(row)
        assert wiring == "顺时针"
        assert field == ("向纸内，顺时针" if inward else "向纸外，逆时针")
        current = Fraction(result.split()[0])
        assert current * r * t == turns * (start - end) * 1000  # μA versus mWb
        status = "未超量程" if current < limit else "恰达量程" if current == limit else "超量程"
        assert result == f"{current} μA，{status}且{'右' if inward else '左'}偏"
        states.add((status, inward))
    assert len(states) == 6


def test_transformer_power_balance_both_ratios_and_line_loss_threshold():
    ratios = set()
    for row in _boss_cases(H, "u11.boss04"):
        primary, vin, vout, load = _given_numbers(row)
        _, turns, current = _values(row)
        secondary = Fraction(turns.split()[0])
        assert vin * secondary == vout * primary
        exact = vout**2 / load / vin
        assert current == f"{float(exact):.3f} A"
        assert len(current.split()[0].replace(".", "").lstrip("0")) == 3
        ratios.add(secondary > primary)
    assert ratios == {True, False}
    levels = set()
    for row in _boss_cases(H, "u11.boss07"):
        r, u, p_kw, alarm, high, low, c_uf = _given_numbers(row)
        loss, trigger, energy = _values(row)
        amps = 1000 * p_kw / u
        dissipated = p_kw * 1000 - (u - amps * r) * amps
        assert Fraction(loss.split()[0]) == dissipated
        volts = high if dissipated > alarm else low
        assert trigger == ("低于报警值，10 V" if dissipated > alarm else "未低于报警值，5 V")
        assert Fraction(energy.split()[0]) * 2 == c_uf * volts**2
        levels.add(dissipated)
    assert {19, 20, 21} <= levels


def test_speed_histogram_area_and_pressure_with_acceleration():
    rows = list(_bank_cases(H, "u12.t02.s2"))
    (histogram,) = [row for row, p in rows if "直方图" in p["sc"]]
    widths = [int(v) for v in re.findall(r"(\d+) m/s", histogram["stem_zh_template"])]
    assert widths[0] * 2 == widths[1] and "柱高是乙的两倍" in histogram["stem_zh_template"]
    assert "分子数相同" in _final(histogram)
    _, spec, _ = _senior_specs("u12.t03.s2")
    signs = set()
    for i, row, p in _cases(spec):
        if i < 0:
            continue
        scene = p["sc"]
        match = re.search("加速([0-9]+)", scene)
        axial = int(match[1]) if match else 0
        if "向下" in scene:
            axial = -axial
        orientation = 0 if "水平" in scene else -1 if "活塞上" in scene else 1
        difference = Fraction(_plain(_final(row)).removesuffix("kPa"))
        assert 1000 * difference * Fraction("0.01") == orientation * 2 * (10 + axial)
        signs.add(difference)
    assert {-2, -1, 0, 1, 2, 3} <= signs


def test_isobaric_gas_uses_absolute_temperature():
    for row, p in _senior_rows("u12.t05.s2"):
        t1, t2 = _numbers(row)
        assert t1 - Fraction("273.15") == p["vt1"]
        assert t1 * p["vV2"] == t2 * p["vV1"]
        for step in row["steps"]:
            assert step["quantity_kind"] == "temp_point" and step["unit_suffix"] == "K"
            assert step["enforce_target_unit"] is True


def test_alpha_beta_and_signed_mass_defect():
    observed = set()
    for row, p in _senior_rows("u13.t06.s2"):
        alphas, betas = _numbers(row)
        assert min(alphas, betas) >= 0 and alphas.denominator == betas.denominator == 1
        assert p["A2"] + 4 * alphas == p["A1"]
        assert p["Z2"] + 2 * alphas - betas == p["Z1"]
        observed.add((alphas == 0, betas == 0))
    assert {(True, False), (False, True), (False, False)} <= observed
    signs = set()
    for row, p in _senior_rows("u13.t07.s2"):
        mass, energy = _numbers(row)
        assert mass + Fraction(str(p["m_fin"])) == Fraction(str(p["m_init"]))
        assert energy == mass * Fraction("931.5")
        signs.add((energy > 0) - (energy < 0))
    assert signs == {-1, 0, 1}


def test_discrete_absorption_and_ionization_threshold():
    states = set()
    levels = {Fraction("10.20"): "第一", Fraction("12.09"): "第二"}
    threshold = Fraction("13.60")
    for row in _boss_cases(H, "u13.boss06"):
        frequency = re.search(r"频率 \(?([\d./]+)\)? × 10¹⁵ Hz", row["stem_zh_template"])[1]
        energy = Fraction(frequency) * Fraction("4.14")
        photon, ionization, nucleus, last = _values(row)
        assert Fraction(photon.split()[0]) == energy
        assert "同位素" in nucleus and last == "1.11，不能"
        if energy in levels:
            assert levels[energy] + "激发态" in ionization and ionization.startswith("不能")
            states.add(levels[energy])
        elif energy >= threshold:
            decision, excess = ionization.split("，")
            assert decision == "能" and Fraction(excess) + threshold == energy
            states.add("threshold" if energy == threshold else "free")
        else:
            assert "不匹配离散跃迁" in ionization
            states.add("off resonance")
    assert len(states) == 5


def test_thermometer_calibration_is_an_interval():
    for row, p in _bank_cases(J, "u03.t01.s4"):
        per_step, temperature = _numbers(row)
        assert per_step * (p["t100"] - p["t0"]) == 100
        assert (p["t100"] - p["t_meas"]) * per_step == 100 - temperature
        assert _display(row["steps"][0]["unit_suffix"]) == "°C"


def test_round_only_the_quantity_requested():
    def check(step, actual, exact):
        prompt = step["prompt_zh"]
        assert "四舍五入" in prompt and "两位小数" in prompt and "不能整除" not in prompt
        assert exact > 0
        assert actual == Fraction(math.floor(100 * exact + Fraction(1, 2)), 100)

    for row, p in _bank_cases(J, "u08.t11.s2"):
        load, percent = _numbers(row)
        # At the lift-off threshold the man's normal force vanishes.
        assert load + p["Gd"] == p["n"] * p["G_man"]
        check(row["steps"][1], percent, 100 * load / (load + p["Gd"]))
    for row, p in _bank_cases(J, "u10.t10.s3"):
        resistance, drop = _numbers(row)
        assert resistance == p["R1"] + p["R2"]
        check(row["steps"][1], drop, p["U"] - p["U"] * p["R2"] / resistance)
    changed = 0
    for row, p in _bank_cases(J, "u10.t12.s1"):
        current, drop = _numbers(row)
        exact = Fraction(p["U"], p["R1"] + p["Rr"])
        check(row["steps"][0], current, exact)
        check(row["steps"][1], drop, p["U"] - p["Rr"] * exact)
        changed += drop != round(current * p["R1"], 2)
        assert "未舍入" in row["steps"][1]["action_zh"]
    assert changed > 0


def test_heater_time_ratio_requires_equal_heat_across_both_resistors():
    ratios = {"四分之一": Fraction(1, 4), "九分之二": Fraction(2, 9), "十六分之三": Fraction(3, 16)}
    seen = set()
    for row in _boss_cases(J, "u11.boss05"):
        s = row["stem_zh_template"]
        voltage = Fraction(re.search(r"用 ([\d.]+) V", s)[1])
        resistors = [Fraction(x) for x in re.findall(r"([\d.]+) Ω", s)]
        if len(resistors) == 1:
            assert "两只 " in s
            resistors *= 2
        a, b = resistors
        direction, power_text, ratio_text = _values(row)
        assert ("左移" if "左端" in s else "右移") in direction
        low, high = [Fraction(x) for x in re.findall(r"([\d.]+) W", power_text)]
        assert low * (a + b) == voltage**2
        assert high * a * b == voltage**2 * (a + b)
        assert ratios[ratio_text] * high == low
        seen.add(ratio_text)
        method = row["steps"][2]["action_zh"]
        assert "发热量相等" in method and "相同时间" not in method
    assert seen == ratios.keys()


def test_no_slip_belt_keeps_edge_speed_and_six_significant_figures():
    repeating = 0
    for row, p in _senior_rows("u04.t06.s2"):
        ratio, omega = _numbers(row)
        r1, r2, w1 = map(Fraction, (p["r1"], p["r2"], p["w1_in"]))
        _six_significant(ratio, r1 / r2)
        _six_significant(omega, r1 * w1 / r2)
        if r1 * w1 / r2 == Fraction(4, 3):
            step = row["steps"][1]
            for ans in ("4/3", "1.33333", "1.333333 rad/s"):
                assert _grade(step, H, ans).is_correct
            for ans in ("1.33", "1.333333 m/s", "−1.33333 rad/s"):
                assert not _grade(step, H, ans).is_correct
            repeating += 1
    assert repeating >= 3


def test_inverse_hall_voltage_density_and_exponent():
    transfer = _senior_specs("u10.t05.s4")[1]["unseen_transfer"]
    coefficient, density = _numbers(transfer)
    # |U|=20 mV, d=1 mm, I=0.2 A, B=0.4 T. Back substitute without rounding.
    assert coefficient * Fraction("0.2") * Fraction("0.4") == Fraction(20 * 1, 10**6)
    assert density * coefficient * Fraction("1.6e-19") == 1
    assert "2.5e22" in _display(transfer["steps"][1]["action_zh"])


def test_compare_forces_before_dividing_by_the_resultant():
    spec = _senior_specs("u06.t09.s1")[2]
    ratios = set()
    for i, row, _ in _cases(spec):
        if i < 0:
            continue
        text = row["stem_zh_template"]
        step = row["steps"][1]
        assert "严格小于1%" in text
        assert "合力非零" in step["action_zh"]
        if "未知" in text:
            assert _response(step) == "还缺力的量级"
            continue
        if "恰为物重" in text:
            magnitude = 1
        elif "一千倍" in text:
            magnitude = 1000
        elif "十倍" in text:
            magnitude = 10
        else:
            magnitude = int(re.search(r"(\d+)倍", text)[1])
        upward = magnitude if "向上" in text else -magnitude
        ratios.add(upward)
        net = upward - 1
        if not net:
            assert _response(step) == "两力平衡"
        else:
            relative_error = Fraction(1, abs(net))
            assert _response(step) == (
                "可以近似忽略" if relative_error < Fraction(1, 100) else "合力非零且不能忽略"
            )
    assert {1, 101, 102, -99, -100} <= ratios


def test_circle_exit_switches_with_charge_or_field_but_not_both():
    spec = _senior_specs("u10.t04.s2")[1]
    polarities = set()
    for i, row, _ in _cases(spec):
        if i < 0:
            continue
        s = row["stem_zh_template"]
        q = -1 if "负粒子" in s else 1
        bz = 1 if "反转磁场" in s else -1
        polarities.add((q, bz))
        # Incoming v along +x, radius one, centre directly above/below entry.
        sign = -q * bz
        for y in (-0.5, 0, 0.5):
            x = -math.sqrt(1 - y * y)
            assert math.dist((x, y + sign), (0, sign)) == pytest.approx(1)
        assert _values(row)[1] == ("场区最上点" if sign > 0 else "场区最下点")
        assert "电性" in row["steps"][1]["action_zh"]
    assert len(polarities) == 4


def test_signed_micrometer_error_and_motor_heat_without_intermediate_rounding():
    corrections = set()
    distinct = 0
    for row in _boss_cases(H, "u07.boss06"):
        s = row["stem_zh_template"].replace("−", "-")
        assert "× 10²⁸" in s and "× 10⁻¹⁹" in s
        s = s.replace("× 10²⁸", "").replace("× 10⁻¹⁹", "")
        length, error, reading, resistance, terminal, density, charge, speed, pi = map(
            Fraction, re.findall(r"[+-]?\d+(?:\.\d+)?", s)
        )
        corrections.add(error)
        diameter = (reading - error) / 1000
        assert diameter == Fraction(4, 10000)
        area = pi * (diameter / 2) ** 2
        rho = area * resistance / length
        current = density * 10**28 * charge * Fraction(1, 10**19) * area * speed / 1000
        direction, resistivity, amps, heat = _values(row)
        assert direction == "由甲流向乙"
        assert resistivity == f"{float(rho * 10**8):.3g} × 10⁻⁸ Ω·m"
        assert amps == format(float(current), "#.3g") + " A"
        assert heat == f"{float(current**2 * resistance):.2f} W"
        assert current * terminal > current**2 * resistance
        distinct += Fraction(heat.split()[0]) != round(
            Fraction(amps.split()[0]) ** 2 * resistance, 2
        )
        assert "带正负号" in row["steps"][1]["action_zh"]
    assert corrections == {Fraction("-0.020"), Fraction("0.020")}
    assert distinct > 0


def test_initial_normal_sign_period_mean_and_dissipation():
    polarities = set()
    for row in _boss_cases(H, "u11.boss01"):
        s = row["stem_zh_template"]
        peak, resistance, period, cycles = _given_numbers(row)
        sign = 1 if "同向" in s else -1
        polarities.add(sign)
        initial, voltages, heat = _values(row)
        assert initial == (
            "磁通量为正的最大值，电动势为零" if sign > 0 else "磁通量为负且绝对值最大，电动势为零"
        )
        rms_coefficient = Fraction(re.fullmatch(r"0 V，(\d+)√2 V", voltages)[1])
        assert 2 * rms_coefficient**2 == peak**2 / 2
        assert Fraction(heat.split()[0]) * resistance == 2 * rms_coefficient**2 * period * cycles
        assert "反向" in row["steps"][0]["action_zh"]
    assert polarities == {-1, 1}


def test_single_photon_cutoff_depends_on_frequency_not_number_of_open_slits():
    observed = {}
    for row in _boss_cases(H, "u13.boss01"):
        s = row["stem_zh_template"]
        assert "× 10¹⁴" in s and "× 10⁻¹⁵" in s
        freq, planck, work = map(
            Fraction, re.findall(r"\d+(?:\.\d+)?", s.replace("× 10¹⁴", "").replace("× 10⁻¹⁵", ""))
        )
        photon, cutoff, record = _values(row)
        v = Fraction(cutoff.split()[0])
        assert Fraction(photon.split()[0]) == planck * freq / 10 == work + v
        blocked = "遮住一条缝" in s
        observed.setdefault(freq, {})[blocked] = v
        assert "遏止电压不变" in record and "局域" in record
        assert ("单缝衍射" if blocked else "条纹") in record
        assert "通光" in row["steps"][2]["action_zh"]
    assert len(observed) == 4
    assert all(values[True] == values[False] for values in observed.values())


def _guide_text(row):
    return "\n".join(
        text
        for t in row["steps"]
        for text in (
            t["prompt_zh"],
            t["why_zh"],
            t["action_zh"],
            *(h["prompt_zh"] for h in t["hints"]),
        )
    )


def test_stationary_lever_changes_effort_when_only_its_direction_changes():
    # Length 2, midpoint load 1, angles measured from the horizontal.
    def lever(angle, vertical):
        radius = math.radians(angle)
        weight_arm = math.cos(radius)
        effort_arm = 2 * weight_arm if vertical else 2
        return weight_arm, effort_arm, weight_arm / effort_arm

    seen = set()
    for row, _ in _bank_cases(J, "u08.t06.s2"):
        s = row["stem_zh_template"]
        first, result = _values(row)
        assert "垂线" in first
        if "不动" in s:
            assert "杆缓慢转动" not in s
            assert "方向" in row["steps"][0]["prompt_zh"]
            # In this case only the effort changes direction.
            for angle in (1, 30, 45, 89):
                g1, d1, f1 = lever(angle, False)
                g2, d2, f2 = lever(angle, True)
                assert g1 == g2 and d1 > d2 and f2 > f1
            assert "动力臂变短" in result and "更大动力" in result
            seen.add("fixed")
        elif "始终竖直向上" in s:
            assert lever(0, True)[2] == lever(70, True)[2]
            assert "动力不变" in result
            seen.add("vertical")
        elif "降至水平" in s:
            assert lever(70, False)[2] < lever(0, False)[2]
            assert "动力增大" in result
            seen.add("lower")
        else:
            assert "向上转" in s and "始终垂直" in s
            assert lever(15, False)[0] > lever(60, False)[0]
            assert "重力臂减小" in result or "水平距离减小" in result
            seen.add("raise")
    assert seen == {"fixed", "vertical", "lower", "raise"}


def test_solenoid_sides_and_axis_do_not_require_the_same_field_line():
    # Sum axial components of dl × (observation − source) / distance³ in
    # the symmetric coil. x right, y away, z up. Front current is downward.
    def horizontal_field(z):
        terms = []
        for k in range(-6, 7):
            for i in range(96):
                theta = i * math.tau / 96
                y = math.cos(theta)
                dz = z - math.sin(theta)
                terms.append(
                    (y * y - math.sin(theta) * dz) / ((k / 6) ** 2 + y * y + dz * dz) ** 1.5
                )
        return math.fsum(terms)

    assert horizontal_field(0) > 0 > horizontal_field(2)
    direct = bank(J)["j_phys.u12.t01.s2"]["unseen_transfer"]
    inverse = bank(J)["j_phys.u12.t02.s3"]["unseen_transfer"]
    before, after = _values(direct)
    pole, current = _values(inverse)
    assert before.startswith("指向右") and "N 极指向左" in after
    assert "右端是 N 极" in pole and "竖直向下" in current
    for row in (direct, inverse):
        assert not re.search(r"同一条?闭合|补全同一|属于同一条?磁感线", _guide_text(row))
    for _, item in _reachable_examples(KC_TEMPLATE_REGISTRY["j_phys.m8.k2"], True):
        assert "电流方向向下" in item.correct_zh and "downward" in item.correct_en
        assert "管内中央" in item.steps_zh[2] and "central field" in item.explanation_en


def test_slide_on_two_tracks_compares_like_objects_and_accounts_for_heat():
    transfer = bank(J)["j_phys.u08.t04.s1"]["unseen_transfer"]
    assert "滑块" in transfer["stem_zh"] and "滑块" in transfer["steps"][0]["prompt_zh"]
    assert "球" not in _guide_text(transfer)
    assert _values(transfer) == ["一样多", "甲，乙有一部分机械能转化为内能"]
    # Same drop and zero launch speeds do not imply equal final speeds.
    second = transfer["steps"][1]
    for wrong in ("相同，只要下降高度相等就行", "乙，摩擦会提供额外动能"):
        assert wrong in second["options"].values()
        assert not _grade(second, J, wrong).is_correct


def test_resistor_model_and_alternative_measurement_setups():
    transfer = bank(J)["j_phys.u11.t04.s1"]["unseen_transfer"]
    step = transfer["steps"][1]
    assert "电阻" in step["action_zh"] and "忽略灯丝温度变化" not in _guide_text(transfer)
    resistance = Fraction(220**2, 100)
    assert 110**2 / resistance == 25 and _plain(_response(step)).startswith("25W")
    cases = [
        ("u01.t06.s3", "斜面全长", "挡片"),
        ("u03.t05.s4", "单独加热", "两种外层液体"),
        ("u06.t05.s2", "摆球", "小车实际"),
        ("u06.t11.s2", "传送带", "上层物块"),
        ("u07.t13.s1", "测力计", "漂浮和完全浸入各"),
        ("u11.t09.s1", "电池", "线圈发热"),
        ("u12.t02.s4", "软铁块", "把磁铁的重力"),
    ]
    for suffix, trigger, forbidden in cases:
        rows = [row for row, _ in _bank_cases(J, suffix) if trigger in row["stem_zh_template"]]
        assert rows, suffix
        for row in rows:
            assert forbidden not in _guide_text(row), suffix


def _transfers(suffix):
    return [s["unseen_transfer"] for s in _senior_specs(suffix)]


@pytest.mark.parametrize(
    ("suffix", "model", "unrelated"),
    [
        ("u01.t02.s3", r"速度.*加速度", "最高点"),
        ("u02.t05.s3", r"支持力.*重力.*加速度", "曲率中心"),
        ("u02.t08.s4", r"沿坡.*平衡|沿坡.*合力", "无其他外力时"),
        ("u04.t02.s1", r"间隔.*水平|水平.*间隔", "共同描线"),
        ("u05.t06.s3", r"重力功|重力做功", "实测加速度"),
        ("u06.t06.s3", r"场强.*位置", "光滑势能曲线"),
        ("u07.t04.s3", r"负载.*并联|并联.*负载", "串联限流方案"),
        ("u07.t05.s3", r"测微器.*直径", "焦耳热"),
        ("u07.t06.s1", r"均匀.*直流|直流.*均匀", "测电阻，电流来自哪里"),
        ("u07.t12.s1", r"圆环.*磁场", "条形磁铁"),
        ("u08.t04.s1", r"观察者", "列车速度"),
        ("u08.t05.s3", r"光电门.*速度", "摆线"),
        ("u09.t03.s1", r"最低点.*振动", "摆球质量"),
        ("u09.t07.s2", r"板厚.*侧移", "虚像"),
        ("u09.t08.s2", r"光纤.*侧壁", "点光源"),
        ("u10.t01.s2", r"直导线.*安培力", "闭合框"),
        ("u10.t04.s1", r"直边界.*时间", "条形磁场"),
        ("u10.t07.s3", r"固定.*环", "导体棒两端"),
        ("u10.t08.s3", r"电阻环.*磁力", "匀速拉出"),
        ("u11.t05.s4", r"铭牌.*一次.*二次", "自耦"),
        ("u12.t06.s1", r"气罐.*物质的量", "混合时无反应"),
        ("u13.t04.s2", r"正.*最近距离", "计数实验"),
    ],
)
def test_transfer_prompts_and_guidance_use_the_actual_model(suffix, model, unrelated):
    for row in _transfers(suffix):
        first, second = row["steps"]
        assert re.search(model, first["prompt_zh"] + " " + _response(first)), row["stem_zh"]
        assert unrelated not in _guide_text(row)
        assert _plain(_response(second)) == _plain(row["final_answer"])


def test_cart_observer_and_sliding_block_use_signed_velocities():
    seen = set()
    for row in _transfers("u08.t04.s1"):
        stem = row["stem_zh"]
        assert "甲向右4 m/s，乙向左2 m/s" in stem
        direction, v = re.search(r"观察者匀速向(左|右)(\d+) m/s", stem).groups()
        u = int(v) * (-1 if direction == "左" else 1)
        # In the observer's frame, conserve momentum during sticking.
        common = Fraction((4 - u) + (-2 - u), 2)
        assert common == 1 - u
        assert _plain(_final(row)) == f"{common}m/s"
        assert "守恒" in _values(row)[0]
        seen.add(common)
    assert seen == {-1, 0, 3}
    paths = [(-2, 0, 2), (2, 4, 2), (0, -1, -2)]
    for row, velocities in zip(_transfers("u01.t02.s3"), paths, strict=True):
        speeds = list(map(abs, velocities))
        a, b, c = speeds
        expected = "始终增大" if a < b < c else "先减小后增大" if b < a else "先增大后减小"
        assert _final(row) == expected


def test_platform_pressure_and_friction_are_determined_by_the_correct_axis():
    seen = set()
    for row in _transfers("u02.t05.s3"):
        s = row["stem_zh"]
        if "匀速" in s:
            ay = 0
        else:
            assert "减速" in s
            ay = 1 if "下降" in s else -1
        normal = 10 + ay  # A one-kilogram load with a representative acceleration.
        expected = (
            "等于货物重力" if normal == 10 else "比货物重力大" if normal > 10 else "比货物重力小"
        )
        assert _final(row) == expected
        seen.add(ay)
    assert seen == {-1, 0, 1}
    for row in _transfers("u02.t08.s4"):
        s = row["stem_zh"]
        # At sin(theta)=3/5, cos(theta)=4/5, a 7.5 N horizontal force
        # balances a 10 N load tangentially. A normal push changes no projection.
        magnitude = 7.5 + (-0.1 if "减小" in s else 0.1 if "增加" in s else 0)
        need = 10 * 0.6 - magnitude * 0.8
        assert abs(need) < 0.2 * (10 * 0.8 + magnitude * 0.6)
        if "法向压紧" in s:
            assert need == 0 and _final(row) == "仍为零"
        else:
            assert _final(row) == ("转为沿坡向上" if need > 0 else "转为沿坡向下")


def test_ticker_and_gate_measurements_use_actual_distances_and_intervals():
    ratios = set()
    for row in _transfers("u04.t02.s1"):
        first, second = map(int, re.findall(r"(\d+) cm", row["stem_zh"]))
        intervals = 2 if "两个帧间隔" in row["stem_zh"] else 1
        ratio = Fraction(first, intervals * second)
        ratios.add(ratio)
        assert (
            _final(row) == {Fraction(1, 2): "甲是乙的一半", 1: "两者相同", 2: "甲是乙的两倍"}[ratio]
        )
    assert ratios == {Fraction(1, 2), 1, 2}
    for row in _transfers("u08.t05.s3"):
        s = row["stem_zh"]
        width = int(re.search(r"宽(\d+) mm", s)[1])
        dt = int(re.search(r"遮光(\d+) ms", s)[1])
        sign = -1 if "向左通过" in s else 1
        assert _plain(_final(row)) == f"{sign * Fraction(width, dt)}m/s"
    for i, row, _ in _cases(_senior_specs("u01.t03.s3")[2]):
        if i >= 0:
            assert "纸带" in row["stem_zh_template"]
            assert "挡片" not in _guide_text(row)
            assert "间隔" in _response(row["steps"][0])


def test_actual_vs_limiting_friction_on_a_moving_conveyor():
    directions = set()
    for i, row, _ in _cases(_senior_specs("u03.t09.s4")[2]):
        if i < 0:
            continue
        s = row["stem_zh_template"]
        assert "向上" in s and "静止" in s
        slope = int(re.search(r"沿坡分量为(\d+) N", s)[1])
        friction = int(re.search(r"滑动摩擦.*?(\d+) N", s)[1])
        net = friction - slope
        description, result = _values(row)
        assert "相对" in description and "滑动摩擦" in description
        assert result == ("沿坡向上加速" if net > 0 else "沿坡向下加速" if net < 0 else "对地静止")
        directions.add((net > 0) - (net < 0))
    assert directions == {-1, 0, 1}


def test_energy_loss_and_signed_area_of_electric_field():
    for row in _transfers("u05.t06.s3"):
        gravity, gain = map(Decimal, re.findall(r"([0-9.]+) J", row["stem_zh"]))
        drag = gain - gravity
        assert drag < 0
        assert _plain(_final(row)) == f"{int(-drag * 100 / gravity)}%"
    seen = set()
    for row in _transfers("u06.t06.s3"):
        s = row["stem_zh"]
        assert "初动能4 μJ" in s and "电荷量为+1 μC" in s
        area = 0 if "面积为零" in s else int(re.search(r"面积([+−]\d+) V", s)[1].replace("−", "-"))
        energy = 4 + area  # a microcoulomb times a volt gives a microjoule
        assert _plain(_final(row)) == f"{energy}μJ"
        assert energy >= 0
        seen.add(area)
    assert seen == {-2, 0, 2}


def test_loaded_divider_meter_zero_and_range_in_transfers():
    for row in _transfers("u07.t04.s3"):
        s = row["stem_zh"]
        assert "恒为6 V" in s and "负载与下段并联" in s
        top, bottom = map(int, re.findall(r"(\d+) Ω", s))
        # Current through the upper leg is twice the load current.
        volts = 6 * bottom / (2 * top + bottom)
        assert _plain(_final(row)) == f"{volts:g}V"
        assert volts < 6 * bottom / (top + bottom)
    offsets = set()
    for row in _transfers("u07.t05.s3"):
        s = row["stem_zh"]
        measured, offset = map(Decimal, re.findall(r"([+-]?\d+\.\d+) mm", s.replace("−", "-")))
        assert _plain(_final(row)) == f"{measured - offset:.3f}mm"
        offsets.add(offset)
    assert min(offsets) < 0 < max(offsets)
    for row in _transfers("u07.t06.s1"):
        s = row["stem_zh"]
        limit, unit = re.search(r"(\d+) (V|mA)挡", s).groups()
        assert "六成" in s and _plain(_final(row)) == f"{int(limit) * 0.6:g}{unit}"
        opposite = "mA" if unit == "V" else "V"
        assert not _grade(row["steps"][-1], H, f"{int(limit) * 0.6:g} {opposite}").is_correct


def test_fibre_incidence_and_critical_sidewall_limit():
    observed = set()
    for row in _transfers("u09.t08.s2"):
        critical, axis = map(int, re.findall(r"(\d+)°", row["stem_zh"]))
        normal_angle = 90 - axis
        observed.add(normal_angle)
        if normal_angle == critical:
            assert _final(row) == "恰在临界"
        elif math.sin(math.radians(normal_angle)) > math.sin(math.radians(critical)):
            assert "全反射" in _final(row)
        else:
            assert "有透射" in _final(row)
    assert observed == {50, 60, 70}
    for row in _transfers("u09.t07.s2"):
        old, offset, new = map(int, re.findall(r"(\d+) mm", row["stem_zh"]))
        assert _plain(_final(row)) == f"{offset * new / old:g}mm"


def test_wire_force_cross_product_and_opposite_palm_distractor():
    directions = {(1, 0): "向右", (0, 1): "向上", (0, -1): "向下", (-1, 0): "向左"}
    observed = set()
    for i, row, _ in _cases(_senior_specs("u10.t01.s1")[1]):
        if i < 0:
            continue
        first, _ = row["steps"]
        s = row["stem_zh_template"]
        ix, iy = next(v for v, n in directions.items() if "电流" + n in s)
        bz = 1 if "磁场向外" in s else -1
        force = (iy * bz, -ix * bz)
        observed.add(force)
        assert _final(row) == directions[force]
        right = _response(first)
        assert "穿入手心" in right
        (wrong,) = [v for v in first["options"].values() if "穿出手心" in v]
        result = _grade(first, H, wrong)
        assert not result.is_correct and result.misconception_code == "hp_ampere_lhr_angle_err"
    assert observed == set(directions)
    for row in _transfers("u10.t02.s3"):
        # vx > 0, Bz < 0, q < 0. The magnetic force points down.
        s = row["stem_zh"]
        assert "向右" in s and "垂直纸面向里" in s
        force_x = -1 if "电场向右" in s else 1 if "电场向左" in s else 0
        result = _final(row)
        assert "磁力向下" in result
        assert {1: "动能增", 0: "变化率为零", -1: "动能减"}[force_x] in result


def test_fixed_ring_open_gap_and_winding_ratio():
    for row in _transfers("u10.t07.s3"):
        s = row["stem_zh"]
        assert "固定导体环" in s and "总电阻2 Ω" in s
        flux_rate = float(re.search(r"([0-9.]+) Wb", s)[1])
        assert flux_rate > 0
        amps = 0 if "绝缘缺口" in s else flux_rate / 2
        assert Fraction(_final(row).split()[0]) == amps
    for row in _transfers("u11.t05.s4"):
        s = row["stem_zh"]
        first, unit, second, actual = re.search(
            r"(\d+) (A|V)比(\d+) \2.*?为([0-9.]+) \2", s
        ).groups()
        scaled = Fraction(actual) * int(first) / int(second)
        number, prefix, answer_unit = re.fullmatch(
            r"([0-9.]+)(k?)([AV])", _plain(_final(row))
        ).groups()
        assert answer_unit == unit
        assert Fraction(number) * (1000 if prefix == "k" else 1) == scaled


def test_scattering_turnaround_is_energy_balance_and_hint_does_not_name_result():
    for row in _transfers("u13.t04.s2"):
        s = row["stem_zh"]
        if "都加倍" in s:
            charge, energy = 2, 2
        else:
            charge = 2 if "中心电荷量加倍" in s else 1
            energy = 2 if "入射动能加倍" in s else 1
        expected = {0.5: "减半", 1: "不变", 2: "加倍"}[charge / energy]
        first, last = row["steps"]
        assert "电势能" in _response(first) and _response(last) == expected
        for code in set(last["distractor_misconceptions"].values()):
            question = _followup(last["kc_id"], last["step_id"], code)
            assert expected not in question


def _option_identity(text):
    """同一量用不同的小数位数或近似号表示也要复核。保留符号、单位大小写和指数。"""
    token = _plain(text)
    number = re.fullmatch(r"约?(?:为)?([+-]?(?:\d+(?:\.\d*)?|\.\d+))([^\d.].*|)", token)
    if number:
        return str(Fraction(number[1])) + number[2]
    return token


@pytest.mark.parametrize("subject", SUBJECTS)
def test_no_cross_kc_option_reuse_in_physics(subject):
    assert _option_identity("约0.50 m") == _option_identity("0.5 m")
    assert _option_identity("−0.50 m") != _option_identity("0.5 m")
    assert _option_identity("1 mW") != _option_identity("1 MW")
    owners = {}
    for _, kid, spec in _specs(subject):
        for i, row, _ in _cases(spec):
            groups = {
                field: _texts(row[field])
                for field in ("eedi_choices", "final_options")
                if row.get(field)
            }
            groups.update(
                {
                    t["step_id"]: list(t["options"].values())
                    for t in row["steps"]
                    if t.get("options")
                }
            )
            for field, values in groups.items():
                tag = kid, i, field
                key = tuple(sorted(map(_option_identity, values)))
                assert len(set(key)) == len(values), (key, tag)
                prev = owners.setdefault(key, tag)
                assert prev[0].partition("#")[0] == kid.partition("#")[0], (key, tag, prev)


def _wrong_choice(step, text, code):
    value = _plain(text)
    (key,) = [key for key, label in step["options"].items() if _plain(label) == value]
    assert key != step["expected_answer"]
    for answer in (key, step["options"][key]):
        result = _grade(step, H, answer)
        assert not result.is_correct and result.misconception_code == code, (answer, result)
    return _followup(step["kc_id"], step["step_id"], code)


def test_signed_work_and_segmented_field_distractors():
    for i, row, _ in _cases(bank(H)["h_phys.u05.t01.s2"]):
        if i >= 0:
            work = (12, 20, 50, -4)[i]
            last = row["steps"][-1]
            assert _response(last) == f"{work} J".replace("-", "−")
            assert "力" in _wrong_choice(
                last, f"{-work} J" if work > 0 else "+4 J", "sign_inversion"
            )
    for i, row, _ in _cases(_senior_specs("u06.t05.s2")[1]):
        if i < 0:
            continue
        s = row["stem_zh_template"].replace("−", "-")
        lengths = list(map(Decimal, re.findall(r"(\d+\.\d+) m", s)))
        fields = list(map(int, re.findall(r"([+-]?\d+)(?=、| V/m)", s)))
        if len(fields) == 2 and len(lengths) == 1:
            lengths = [lengths[0] / 2] * 2
        assert lengths and fields
        drop = sum(x * e for x, e in zip(lengths, fields, strict=True))
        assert _plain(_final(row)) == f"{int(drop)}V"
        if drop:
            text = f"{-int(drop):+d} V"
            q = _wrong_choice(row["steps"][-1], text, "hp_vector_sign_unassigned")
            assert "电势" in q
        else:
            assert min(fields) < 0 < max(fields)


def test_open_secondary_wrong_current_assumption_and_sticking_loss():
    for row, p in _senior_rows("u11.t04.s1"):
        first, last = row["steps"]
        assert float(last["expected_answer"]) > 0
        assert math.isclose(
            float(last["expected_answer"]) * p["n1"], p["U1"] * p["n2"], rel_tol=2e-6
        )
        assert "0" in last["distractor_misconceptions"]
        result = _grade(last, H, "0")
        assert not result.is_correct and result.misconception_code == "hp_trans_dc_or_causal_order"
        assert "开路" in _followup(last["kc_id"], last["step_id"], result.misconception_code)
    case = _transfers("u08.t04.s3")[0]
    first, last = case["steps"]
    assert 2 * 3 + 3 * (-2) == 0 and float(first["expected_answer"]) == 0
    a, b = 2 * 3**2 / 2, 3 * (-2) ** 2 / 2
    assert float(last["expected_answer"]) == a + b
    result = _grade(last, H, str(int(a - b)))
    assert not result.is_correct and result.misconception_code == "hp_vector_sign_unassigned"
    assert "动能" in _followup(last["kc_id"], last["step_id"], result.misconception_code)


def test_turntable_and_helical_pitch_error_paths():
    for i, row, _ in _cases(_senior_specs("u04.t05.s2")[1]):
        if i >= 0:
            s = row["stem_zh_template"]
            omega = int(re.search(r"角速度(\d+)", s)[1])
            radius = float(re.search(r"半径([0-9.]+)", s)[1])
            speed = omega * radius
            acc = speed * speed / radius
            last = row["steps"][-1]
            assert _plain(_final(row)) == f"{0.5 * acc:g}N"
            _wrong_choice(last, f"{acc:g} N", "hp_dim_homogeneity_exp_err")
            _wrong_choice(last, "0 N", "hp_accel_dir_vel_dir_mix")
    case = _transfers("u10.t03.s1")[2]
    s = case["stem_zh"]
    assert "周期2 ms" in s and "磁感应强度加倍" in s and "正200 m/s" in s
    assert Fraction(_final(case).split()[0]) == Fraction(200 * 2, 2 * 1000)
    last = case["steps"][-1]
    _wrong_choice(last, "200 m", "hp_dim_homogeneity_exp_err")
    _wrong_choice(last, "0.40 m", "domain_boundary_omitted")
    _wrong_choice(last, "0.80 m", "formula_misapplied")


def test_tare_is_removed_from_each_bottle_reading():
    values = set()
    for i, row, _ in _cases(bank(J)["j_phys.u05.t06.s3"]):
        if i < 0:
            continue
        empty, water, liquid = map(int, re.findall(r"(\d+) g(?!/)", row["stem_zh_template"]))
        assert min(water, liquid) > empty
        rho = Fraction(liquid - empty, water - empty)
        label = re.fullmatch(r"([0-9.]+)g/cm\^3", _plain(_final(row)))
        assert label and Fraction(label[1]) == rho
        values.add(rho)
        if water == liquid:
            last = row["steps"][-1]
            mistake = _grade(last, J, "0 g/cm³")
            assert (
                not mistake.is_correct and mistake.misconception_code == "jp_density_exp_order_bias"
            )
            tip = _followup(last["kc_id"], last["step_id"], mistake.misconception_code)
            assert "净质量" in tip and "相减" in tip
    assert len(values) >= 5 and 1 in values


def test_terminal_speed_in_accelerating_car_requires_signed_acceleration():
    for row in _transfers("u03.t01.s3"):
        stem = row["stem_zh"]
        assert "2 cm" in stem and "竖直落差10 cm" in stem
        v0 = 2 if "初速度为+2" in stem else -2
        tangent = Fraction(2, 10) * (1 if "向后偏" in stem else -1)
        assert "2 s" in row["steps"][-1]["prompt_zh"]
        correct = v0 + 20 * tangent
        assert int(_plain(_final(row)).removesuffix("m/s")) == correct
        inverted = v0 + 20 / tangent
        _wrong_choice(row["steps"][-1], f"{int(inverted):+d} m/s", "hp_incline_sin_cos_swap")


def test_no_continued_acceleration_after_exiting_plates():
    row = _transfers("u06.t09.s4")[0]
    first, last = row["steps"]
    assert "板长10 cm" in row["stem_zh"] and "出射角的正切为0.2" in row["stem_zh"]
    inside = 10 * 0.2 / 2
    assert inside == float(first["expected_answer"])
    assert float(last["expected_answer"]) == inside + 20 * 0.2
    continued = inside * ((20 + 10) / 10) ** 2
    mist = _grade(last, H, str(int(continued)))
    assert not mist.is_correct and mist.misconception_code == "domain_boundary_omitted"
    tip = _followup(last["kc_id"], last["step_id"], mist.misconception_code)
    assert re.search(r"(?:出板|板外|离开偏转板).*加速度", tip) and "边界" in tip


def test_nonzero_flux_excursion_can_have_zero_average_emf():
    spec = _senior_specs("u10.t09.s1")[1]
    for i, row, _ in _cases(spec):
        if i < 0:
            continue
        stem = row["stem_zh_template"]
        last = row["steps"][-1]
        assert "20匝" in stem and "mWb" in stem
        if "回到原值" in stem:
            assert _plain(_final(row)) == "0V"
            continue
        dt, initial, final = re.search(
            r"([0-9.]+) s内从(-?\d+)(?:增至|减到|变到)(-?\d+)", stem.replace("−", "-")
        ).groups()
        delta = Fraction(int(initial) - int(final), 1000)
        per_turn = delta / Fraction(dt)
        assert Fraction(_plain(_final(row)).removesuffix("V")) == 20 * per_turn
        _wrong_choice(last, f"{float(per_turn):+g} V", "hp_faraday_turns_n_drop")
        _wrong_choice(last, f"{float(20000 * per_turn):+g} V", "hp_dim_homogeneity_exp_err")


def test_steady_belt_drive_can_recover_work_when_block_is_faster():
    saved = set()
    for i, row, _ in _cases(_senior_specs("u05.t08.s3")[1]):
        if i < 0:
            continue
        stem = row["stem_zh_template"]
        assert "4 m/s" in stem and "1 kg" in stem
        v0 = int(re.search(r"初速度\+?(\d+)", stem)[1])
        heat = Fraction((v0 - 4) ** 2, 2)
        delta = Fraction(16 - v0**2, 2)
        drive = Fraction(_plain(_final(row)).removesuffix("J"))
        assert drive == heat + delta
        saved.add((drive > 0) - (drive < 0))
    assert saved == {-1, 0, 1}


def test_forced_period_and_free_period_are_independent():
    spec = next(z["spec"] for z in records(H, "boss") if z["boss_id"] == "h_phys.u09.boss02")
    for i, row, _ in _cases(spec):
        if i < 0:
            continue
        stem = row["stem_zh_template"]
        length, frequency = map(
            float, re.search(r"摆长为 ([\d.]+) m.*频率为 ([\d.]+) Hz", stem).groups()
        )
        natural, steady, travel = row["steps"]
        assert "π² 约为 10" in stem
        assert math.isclose(float(_response(natural).split()[0]), 2 * math.sqrt(length))
        assert math.isclose(float(_response(steady).split()[0]) * frequency, 1)
        amp = float(re.search(r"振幅 ([\d.]+) cm", stem)[1])
        assert frequency * 2 == int(frequency * 2)
        assert math.isclose(float(_response(travel).split()[0]), 4 * amp * frequency * 2)


def _magnitude(label, unit):
    s = _plain(label)
    if s == "0":
        return Fraction(0)
    assert s.endswith(unit), s
    return Fraction(s.removesuffix(unit))


def test_frame_gaps_and_stopped_car_in_a_recording_window():
    frames = (1, 2, 5 - 1, 15 - 10, 3 * (3 - 1))
    for i, row, _ in _cases(_senior_specs("u01.t03.s1")[1]):
        if i < 0:
            assert "只知道电压" in row["stem_zh"] and "尚缺实际打点频率" in _final(row)
            continue
        assert "每秒等时拍摄50帧" in row["stem_zh_template"]
        n = frames[i]
        assert _magnitude(_final(row), "s") == Fraction(n, 50)
        for count in (n - 1, n + 1):
            _wrong_choice(row["steps"][-1], f"{count / 50:g} s", "hp_ticker_period_count_err")
    windows = set()
    for i, row, _ in _cases(_senior_specs("u01.t07.s2")[1]):
        if i < 0:
            # From v²/2x, then run the last second backwards.
            assert "12 m/s" in row["stem_zh"] and "24 m" in row["stem_zh"]
            assert _magnitude(_final(row), "m") == Fraction(12**2, 4 * 24)
            continue
        stem = row["stem_zh_template"]
        assert "10 m/s" in stem and "5 s时恰好停下" in stem
        a, b = map(int, re.search(r"窗口从(\d+)(?: s)?到(\d+) s", stem).groups())
        distance = max(0, 5 - a) ** 2 - max(0, 5 - b) ** 2
        assert _magnitude(_final(row), "m") == distance
        windows.add((a < 5, b > 5))
    assert windows == {(True, True), (True, False), (False, True)}


def test_scale_reading_and_two_block_unilateral_contact():
    for i, row, _ in _cases(_senior_specs("u02.t01.s2")[1]):
        if i < 0:
            assert "仍与桌面相切" in row["stem_zh"] and "临界" in _final(row)
            continue
        stem = row["stem_zh_template"]
        loads = list(map(int, re.findall(r"(\d+) N", stem)))
        weight = loads[0]
        pull = 0 if "尚未" in stem else loads[1]
        assert _magnitude(_final(row), "N") == max(0, weight - pull)
        if pull > weight:
            assert "已提离" in stem
            _wrong_choice(row["steps"][-1], f"{pull - weight} N", "hp_normal_force_dir_err")
    states = set()
    for i, row, _ in _cases(_senior_specs("u03.t08.s4")[1]):
        if i < 0:
            assert "30 N" in row["stem_zh"] and "下块0.5 kg" in row["stem_zh"]
            assert _magnitude(_final(row), "N") == 30 / (1 + 0.5)
            continue
        stem = row["stem_zh_template"]
        assert "质量各1 kg" in stem and "无黏附" in stem and "静平衡" in stem
        pull = int(re.search(r"上拉(\d+) N", stem)[1])
        # The spring still pushes up by 20 N. If unconstrained, the upper
        # block would accelerate at pull-10 and the lower one at 20-10.
        need = Fraction((20 - 10) - (pull - 10), 2)
        states.add((need > 0) - (need < 0))
        contact = _magnitude(_final(row), "N")
        assert contact == max(0, need)
        a_top = pull + contact - 10
        a_base = 20 - 10 - contact
        assert a_top >= a_base and contact * (a_top - a_base) == 0
        if need < 0:
            tip = _wrong_choice(row["steps"][-1], f"{10 - pull} N", "domain_boundary_omitted")
            assert "拉住" in tip and "无黏附" in tip
    assert states == {-1, 0, 1}


def test_reverse_entry_belt_separates_rest_and_no_slip():
    v0, belt, acc = -2, 2, 2
    stop = -v0 / acc
    stick = (belt - v0) / acc
    assert 0 < stop < stick

    def position(t):
        return t * (v0 + acc * t / 2)

    left = abs(position(stop))
    net = position(stick)
    path = left + abs(net - position(stop))
    mark = belt * stick - net
    lengths = (abs(net), left, path, belt * stop - position(stop), mark)
    assert len(set(lengths)) == 5
    for i, row, _ in _cases(_senior_specs("u03.t09.s3")[1]):
        if i < 0:
            assert "带右移6 m" in row["stem_zh"] and "块净右移1 m" in row["stem_zh"]
            assert _magnitude(_final(row), "m") == 6 - 1
            continue
        stem = row["stem_zh_template"]
        assert "向左2 m/s" in stem and "向右匀速2 m/s" in stem and "向右2 m/s²" in stem
        assert _magnitude(_final(row), "m") == lengths[i]
        if "划痕" in stem:
            last = row["steps"][-1]
            _wrong_choice(last, f"{path:g} m", "hp_disp_vs_dist_scalar_err")
            tip = _wrong_choice(last, f"{net:g} m", "hp_conveyor_scratch_vs_disp")
            assert "对地速度" in tip and "相对速度" in tip


def test_inclined_belt_friction_at_and_beyond_the_limit():
    regimes = set()
    for i, row, _ in _cases(_senior_specs("u03.t09.s4")[1]):
        if i < 0:
            assert "相对匀速斜带向下滑" in row["stem_zh"]
            assert _magnitude(_final(row), "m/s^2") == (12 - 0.75 * 16) / 2
            continue
        stem = row["stem_zh_template"]
        assert "已达相同速度" in stem and "分量6 N" in stem and "法向力8 N" in stem
        static, kinetic = map(
            Fraction, re.search(r"静摩擦因数([\d.]+)，动摩擦因数([\d.]+)", stem).groups()
        )
        limit = 8 * static
        regimes.add((limit > 6) - (limit < 6))
        required = 6 if limit >= 6 else 8 * kinetic
        assert _plain(_final(row)) == f"向上{float(required):g}N"
        last = row["steps"][-1]
        _wrong_choice(last, f"向下{float(required):g} N", "hp_fric_dir_vs_motion_dir")
        if limit == 6:
            _wrong_choice(last, f"向上{float(8 * kinetic):g} N", "hp_static_vs_kinetic_fric")
    assert regimes == {-1, 0, 1}


def test_equal_component_constraint_and_projectile_photo_timing():
    for i, row, _ in _cases(bank(H)["h_phys.u04.t01.s4"]):
        if i < 0:
            assert "收绳1 m/s" in row["stem_zh"] and "60°" in row["stem_zh"]
            assert math.isclose(float(_magnitude(_final(row), "m/s")) * math.cos(math.pi / 3), 1)
            continue
        speed, angle = ((2 * math.sqrt(3), 30), (2 * math.sqrt(2), 45), (2, 60), (1, 90), (4, 120))[
            i
        ]
        assert math.isclose(
            float(_magnitude(_final(row), "m/s")),
            speed * math.cos(math.radians(angle)),
            abs_tol=1e-12,
        )
        if angle == 30:
            assert "2√3" in row["stem_zh_template"]
            _wrong_choice(row["steps"][-1], "+√3 m/s", "formula_misapplied")
    for family, spec in enumerate(_senior_specs("u04.t02.s2")[:2]):
        for i, row, _ in _cases(spec):
            if i < 0:
                expected = "中间一段可能少标了一帧" if family else "与恒定水平速度相符且未漏标"
                assert ("4、8、4格" in row["stem_zh"]) == bool(family)
                assert _final(row) == expected
                continue
            s = row["stem_zh_template"]
            assert "10 m/s²" in s
            if "每格" in s:
                size, first, last = map(
                    int, re.search(r"每格边长(\d+) cm，前后为(\d+)格和(\d+)格", s).groups()
                )
                dy = (last - first) * size
            else:
                first, last = map(Fraction, re.search(r"([\d.]+) cm和([\d.]+) cm", s).groups())
                dy = last - first
            interval = math.sqrt(dy / 100 / 10)
            if family:
                assert math.isclose(float(_magnitude(_final(row), "s")), interval)
                _wrong_choice(row["steps"][-1], f"{interval * 2:g} s", "hp_ticker_period_count_err")
            else:
                dx = float(re.search(r"每段水平(\d+) cm", s)[1]) / 100
                vx = dx / interval
                assert math.isclose(float(_magnitude(_final(row), "m/s")), vx)
                _wrong_choice(row["steps"][-1], f"{vx / 2:g} m/s", "hp_diff_method_odd_drop")


def _contexts(suffix):
    for i, row, _ in _cases(_senior_specs(suffix)[1]):
        if i >= 0:
            yield row["stem_zh_template"].replace("−", "-"), row, row["steps"][-1]


def test_signed_area_and_chain_centre_of_mass():
    for s, row, last in _contexts("u05.t01.s4"):
        a, b, x = map(int, re.search(r"从(-?\d+) N.至?到?(-?\d+) N，前进(\d+) m", s).groups())
        # Integral of a linear force, including pieces below the x-axis.
        work = Fraction(a + b, 2) * x
        assert _magnitude(_final(row), "J") == work
        if a * b < 0:
            crossing = Fraction(x * abs(a), abs(b - a))
            total = (abs(a) * crossing + abs(b) * (x - crossing)) / 2
            assert total > abs(work)
            label = f"{float(total):g} J" if total.denominator <= 2 else f"约{float(total):.3g} J"
            _wrong_choice(last, label, "hp_work_angle_cos_omitted")
    lengths = set()
    for s, row, last in _contexts("u05.t03.s3"):
        assert "均匀细链长4 m，重8 N" in s
        x = Fraction(re.search(r"垂长([\d.]+) m", s)[1])
        lengths.add(x)
        drop = x / 4 * x / 2
        work = 8 * drop
        assert _magnitude(_final(row), "J") == work
        _wrong_choice(last, f"{float(-work):g} J", "hp_vector_sign_unassigned")
        _wrong_choice(last, f"{float(2 * work):g} J", "hp_disp_vs_dist_scalar_err")
    assert lengths == {Fraction(1, 2), 1, 2, 3, 4}


def test_rough_round_trip_and_top_contact_need_distinct_energy_balances():
    for s, row, last in _contexts("u05.t04.s3"):
        assert "两段路程均为2 m" in s
        k, f = map(int, re.search(r"初动能(\d+) J，阻力(\d+) N", s).groups())
        peak = k - 2 * f
        assert peak > 2 * f and _magnitude(_final(row), "J") == peak - 2 * f
        _wrong_choice(last, f"{peak} J", "hp_disp_vs_dist_scalar_err")
        _wrong_choice(last, f"{k} J", "hp_energy_conserv_noncons")
    for s, row, last in _contexts("u05.t04.s4"):
        assert "半径1 m" in s and "最高点处支持力恰好减到零" in s
        heat = int(re.search(r"摩擦耗能(\d+) J", s)[1])
        initial = _magnitude(_final(row), "J")
        speed_square = 2 * (initial - heat - 10 * 2)
        assert speed_square - 10 == 0
        _wrong_choice(last, f"{20 + heat} J", "hp_vert_circ_rope_vs_rod")


def test_isolated_conductor_and_signed_electrostatic_work():
    for s, row, last in _contexts("u06.t03.s2"):
        shell = 0 if "壳原本中性" in s else int(re.search(r"壳总电荷([+-]\d+) nC", s)[1])
        count, prefix = re.search(r"腔内([+-]\d+) ([pn])C", s).groups()
        charge = Fraction(int(count), 1000 if prefix == "p" else 1)
        inside = -charge
        outside = _magnitude(_final(row), "nC")
        assert inside + outside == shell
        _wrong_choice(last, f"{shell:+d} nC" if shell else "0 nC", "hp_electrostatic_shield_in_out")
    changes = {}
    for s, row, last in _contexts("u06.t04.s4"):
        assert "大小为2 μC" in s and "只受静电力" in s
        q = -2 if "负电荷" in s else 2
        if "两个3 V" in s:
            a = b = 3
        else:
            a, b = map(int, re.search(r"从(\d+) V到(\d+) V", s).groups())
        gain = _magnitude(_final(row), "μJ")
        assert gain + q * (b - a) == 0
        changes[a, b, q] = gain
        if a != b:
            tip = _wrong_choice(last, f"{-int(gain):+d} μJ", "sign_inversion")
            assert "动能" in tip and "电势能" in tip
    assert changes[5, 1, -2] == -changes[5, 1, 2] < 0
    assert changes[1, 3, -2] == -changes[1, 3, 2] > 0
    assert changes[3, 3, -2] == 0


def test_plate_change_and_grounded_reference():
    for s, row, last in _contexts("u06.t07.s1"):
        assert "0.012 mF" in s
        start = Fraction("0.012") * 1000
        area = 2 if "正对面积" in s else 1
        spacing = 2 if "板距" in s else 1
        eps = 4 if "四倍" in s else 1
        expected = start * eps * area / spacing
        assert _magnitude(_final(row), "μF") == expected
        _wrong_choice(last, f"{float(expected / 1000):g} μF", "hp_derived_unit_decomp_err")
    states = set()
    for s, row, last in _contexts("u06.t07.s3"):
        assert "下板接地" in s and "4 cm，电压8 V" in s and "离下板1 cm" in s
        fixed = "恒压" in s
        gap = 3 if "下移1 cm" in s else 8 if "8 cm" in s else 2
        field = Fraction(8, gap) if fixed else Fraction(8, 4)
        assert _magnitude(_final(row), "V") == field * 1
        states.add((fixed, gap))
        _wrong_choice(last, f"{-int(field)} V", "hp_phi_x_slope_sign_err")
    assert states == {(True, 2), (True, 8), (False, 3), (False, 8)}


def test_no_field_drift_after_exit_uses_exit_tangent():
    slopes = set()
    for s, row, last in _contexts("u06.t09.s2"):
        assert "板外无场" in s and "水平距离为20 cm" in s
        y, tan = map(Fraction, re.search(r"离场([+-]\d+) cm，正切([+-][\d.]+)", s).groups())
        slopes.add(tan)
        length = 2 * y / tan
        assert length == 20
        drift = 20 * tan
        assert _magnitude(_final(row), "cm") == y + drift
        bad = y * ((length + 20) / length) ** 2
        tip = _wrong_choice(last, f"{int(bad):+d} cm", "domain_boundary_omitted")
        assert "离开" in tip
        _wrong_choice(last, f"{int(drift):+d} cm", "hp_projectile_vx_vy_mix")
    assert len(slopes) == 4 and min(slopes) < 0 < max(slopes)


def test_series_and_shunt_corrections_can_be_undone():
    for s, row, last in _contexts("u07.t04.s4"):
        assert "内接法" in s and "2.4 V" in s and "20 mA" in s
        meter = int(re.search(r"内阻为(\d+) Ω", s)[1])
        load = _magnitude(_final(row), "Ω")
        assert (load + meter) * 20 == 2400
        _wrong_choice(last, "120 Ω", "hp_volt_amp_in_out_bias")
        _wrong_choice(last, f"{120 + meter} Ω", "sign_inversion")
    for i, row, _ in _cases(_senior_specs("u07.t04.s4")[2]):
        if i >= 0:
            s = row["stem_zh_template"]
            assert "外接法" in s and "3 V" in s and "3000 Ω" in s
            total = int(re.search(r"总电流(\d+) mA", s)[1])
            load = _magnitude(_final(row), "kΩ")
            assert total == 3 / load + Fraction(3 * 1000, 3000)
            assert load > Fraction(3, total)
            _wrong_choice(row["steps"][-1], f"{3 / (total + 1):g} kΩ", "sign_inversion")


def test_loaded_cell_intercept_and_inverse_axes():
    for s, row, last in _contexts("u07.t10.s2"):
        assert "电动势3 V、内阻2 Ω" in s and "只串在可调负载支路" in s
        intercept = _magnitude(_final(row), "V")
        if "理想电压表" in s:
            assert intercept == 3
            continue
        r = int(re.search(r"仿真电压表内阻(\d+) Ω", s)[1])
        # At zero load-branch current the meter still draws intercept/r.
        assert intercept + 2 * intercept / r == 3 and 0 < intercept < 3
        _wrong_choice(last, "3 V", "hp_volt_amp_in_out_bias")
    for s, row, last in _contexts("u07.t10.s4"):
        assert "电压倒数对电阻箱阻值倒数" in s
        m, b = map(Fraction, re.search(r"斜率([\d.]+)，截距([\d.]+)", s).groups())
        emf = 1 / b
        inside = _magnitude(_final(row), "Ω")
        for load in (1, 5, 50):
            terminal = emf * load / (inside + load)
            assert 1 / terminal == b + m / load
        _wrong_choice(last, f"{float(m):g} Ω", "hp_xt_vt_slope_area_mix")


def test_parallel_half_deflection_uses_changed_total_current():
    for s, row, last in _contexts("u07.t11.s1"):
        assert "表头内阻100 Ω" in s and "保持前置电阻不变" in s
        series = int(re.search(r"前置电阻(\d+) Ω", s)[1])
        box = _magnitude(_final(row), "Ω")
        # Normalize source emf to 1 V and solve the two node equations.
        full = Fraction(1, series + 100)
        parallel = 100 * box / (100 + box)
        total = 1 / (series + parallel)
        assert total > full
        assert total * parallel / 100 == full / 2
        assert 0 < box < 100
        tip = _wrong_choice(last, "100 Ω", "domain_boundary_omitted")
        assert "半偏" in tip


def test_proper_voltage_and_current_for_motor_heating():
    powers = {}
    for s, row, last in _contexts("u07.t07.s1"):
        assert "端电压为12 V" in s
        voltage = 12
        r = 2 if "绕组电阻为2 Ω" in s else 1
        current = voltage / r if "卡死" in s else 1 if "电流为1 A" in s else 2
        copper = current**2 * r
        shaft = voltage * current - copper
        assert (shaft == 0) == ("卡死" in s)
        target = shaft if "泵轴输出" in s else voltage * current if "消耗的电功率" in s else copper
        assert _magnitude(_final(row), "W") == target
        powers[current, r] = copper
        if shaft > 0:
            _wrong_choice(last, f"{voltage**2 / r:g} W", "hp_non_pure_r_ohm_misuse")
    assert powers == {(2, 1): 4, (12, 1): 144, (1, 2): 2}


def test_tray_impulse_is_not_the_change_in_momentum_alone():
    for s, row, last in _contexts("u08.t02.s1"):
        assert "0.5 kg" in s and "0.2 s" in s and "10 m/s²" in s
        if "速度相等" in s:
            change = 0
        else:
            before = -int(re.search(r"向下(\d+) m/s", s)[1])
            after = 0 if "停止" in s else int(re.search(r"向上(\d+) m/s", s)[1])
            change = Fraction(after - before, 2)
        tray = _magnitude(_final(row), "N·s")
        assert tray - Fraction(1, 2) * 10 * Fraction(1, 5) == change
        _wrong_choice(last, f"{int(change)} N·s", "hp_impulse_thm_net_force")
        _wrong_choice(last, f"{5 * int(tray)} N·s", "formula_misapplied")


def test_slope_drop_ranges_are_mass_weighted():
    restitution = set()
    for s, row, last in _contexts("u08.t05.s1"):
        assert "等高水平抛出" in s and "60 g" in s and "20 g" in s and "60 cm" in s
        x = int(re.search(r"落在前方(\d+) cm", s)[1])
        y = _magnitude(_final(row), "cm")
        assert 60 * x + 20 * y == 60 * 60
        assert 60 * x * x + 20 * y * y <= 60 * 60**2
        ratio = (y - x) / 60
        assert 0 < ratio <= 1
        restitution.add(ratio)
        tip = _wrong_choice(last, f"{60 - x} cm", "formula_misapplied")
        assert "质量" in tip and "时间" in tip
        _wrong_choice(last, f"{3 * (60 + x)} cm", "hp_vector_sign_unassigned")
        _wrong_choice(last, "60 cm", "hp_elastic_mass_ratio_rebound")
    assert 1 in restitution and len(restitution) == 4


def test_elastic_collision_excludes_the_approaching_solution():
    scenarios = 0
    for i, row, _ in _cases(bank(H)["h_phys.u08.t06.s4"]):
        if i < 0:
            continue
        s = row["stem_zh_template"].replace("−", "-")
        m, n, u, v = map(int, re.search(r"质量(\d+)、(\d+)，速度(-?\d+)、(-?\d+)", s).groups())
        assert u > v and m != n
        cm = Fraction(m * u + n * v, m + n)

        def conserved(a, b):
            return (m * a + n * b, m * a * a + n * b * b) == (m * u + n * v, m * u * u + n * v * v)

        ok_x, ok_y = map(int, _plain(_final(row)).split("与"))
        assert (2 * cm - u, 2 * cm - v) == (ok_x, ok_y)
        assert conserved(ok_x, ok_y) and ok_y - ok_x == u - v
        last = row["steps"][-1]
        solutions = []
        for value in last["options"].values():
            a, b = map(int, _plain(value).split("与"))
            if conserved(a, b):
                solutions.append((a, b))
        assert set(solutions) == {(ok_x, ok_y), (u, v)}
        tip = _wrong_choice(last, f"{u}与{v}", "domain_boundary_omitted")
        assert "间距" in tip and "减小" in tip
        assert not conserved(cm, cm) and not conserved(v, u)
        _wrong_choice(last, f"{cm}与{cm}", "hp_particle_model_ref_err")
        _wrong_choice(last, f"{v}与{u}", "hp_elastic_mass_ratio_rebound")
        scenarios += 1
    assert scenarios == 5


def test_micro_prefix_and_sign_in_test_charge_force():
    cases = set()
    for stem, row, last in _contexts("u06.t02.s1"):
        assert "向北" in stem and "4 N/C" in stem
        if "中性" in stem:
            assert _final(row) == "为零"
            continue
        charge = int(re.search(r"电量([+-]\d+) μC", stem)[1])
        cases.add(charge)
        north = Fraction(4 * charge, 10**6)
        direction = "向北" if north > 0 else "向南"
        opposite = "向南" if north > 0 else "向北"
        value = int(10**6 * abs(north))
        assert _plain(_final(row)) == f"{direction}{value}μN"
        _wrong_choice(last, f"{opposite}{value} μN", "hp_coulomb_field_dir_err")
        tip = _wrong_choice(last, f"{direction}{value} N", "hp_si_base_unit_mix")
        assert "微库仑" in tip and "微牛顿" in tip
    assert cases == {-2, -1, 1, 2}


def test_electrostatic_equilibrium_cue_does_not_give_away_null_result():
    counterexamples = 0
    for i, row, _ in _cases(bank(H)["h_phys.u06.t03.s3"]):
        if i < 0:
            continue
        s = row["stem_zh_template"]
        if "相反且等大" in s:
            assert _final(row) == "为零"
            last = row["steps"][-1]
            q = _wrong_choice(last, "接地后才可能为零", "hp_electrostatic_shield_in_out")
            assert "为零" not in q and "感应" in q and "平衡" in q
            counterexamples += 1
        else:
            direction, magnitude = re.search(r"向([上下左右])(\d+) N/C", s).groups()
            rev = {"上": "下", "下": "上", "左": "右", "右": "左"}[direction]
            assert _plain(_final(row)) == f"向{rev}{magnitude}N/C"
    assert counterexamples == 1


def test_spatial_period_ambiguity_and_temporal_delay():
    speeds = set()
    for s, row, last in _contexts("u09.t05.s3"):
        assert "波长6 m" in s and "0.5 s" in s and "向右平移2 m" in s
        direction = -1 if "向左且" in s else 1
        whole = 1 if "一到两个波长" in s else 0
        v = _magnitude(_final(row), "m/s")
        assert 6 * whole < v / 2 < 6 * (whole + 1)
        assert (direction * v / 2 - 2) % 6 == 0
        speeds.add(direction * v)
        _wrong_choice(last, f"{int(v / 4)} m/s", "formula_misapplied")
    assert speeds == {-20, -8, 4, 16}
    for i, row, _ in _cases(bank(H)["h_phys.u09.t05.s4"]):
        if i >= 0:
            s = row["stem_zh_template"]
            assert "周期2 s" in s and "晚0.5 s" in s
            distance = int(re.search(r"相距(\d+) m", s)[1])
            fastest = _magnitude(_final(row), "m/s")
            assert fastest == 2 * distance
            slower = distance / (2 + 0.5)
            assert slower < fastest
            _wrong_choice(row["steps"][-1], f"{slower:g} m/s", "hp_wave_multi_sol_dir_err")


def test_suspension_offset_fringe_intervals_and_reading_bias():
    for s, row, last in _contexts("u09.t03.s3"):
        assert "4.0 s²/m" in s and "球顶" in s
        intercept = Fraction(re.search(r"截距([\d.]+) s²", s)[1])
        r = _magnitude(_final(row), "mm")
        assert r * 4 / 1000 == intercept
        _wrong_choice(last, f"{2 * int(r)} mm", "hp_pendulum_len_bob_radius")
    for s, row, last in _contexts("u09.t09.s2"):
        assert "双缝中心距0.50 mm" in s and "屏1.0 m" in s
        a, b, span = map(Fraction, re.search(r"第(\d+)到第(\d+)条相距([\d.]+) mm", s).groups())
        wavelength = _magnitude(_final(row), "nm")
        assert wavelength * 1000 * (b - a) == 500000 * span
        _wrong_choice(last, f"{int(wavelength * 1000)} nm", "hp_dim_homogeneity_exp_err")
        _wrong_choice(last, f"{int(wavelength * (b - a))} nm", "formula_misapplied")
    for s, row, last in _contexts("u09.t10.s3"):
        assert "第1条至第6条" in s and "5.00 mm" in s
        error = Fraction(-1, 2) if "漏加" in s else Fraction(1, 4)
        start = error if "首端" in s or "两端" in s else 0
        end = 5 + error if "末端" in s or "两端" in s else 5
        measured = _magnitude(_final(row), "mm")
        assert measured * 5 == end - start
        assert (measured == 1) == ("两端" in s)


def test_snell_normal_and_finite_escape_disk():
    for s, row, last in _contexts("u09.t07.s3"):
        assert "圆半径50 mm" in s and "到法线的垂距" in s
        before, after = map(int, re.search(r"(\d+) mm与(\d+) mm", s).groups())
        index = Fraction(_plain(_final(row)))
        assert index * (after / Fraction(50)) == Fraction(before, 50)
        complement = math.sqrt((50**2 - before**2) / (50**2 - after**2))
        _wrong_choice(last, f"{complement:.2f}", "hp_refract_angle_interface_mix")
    for s, row, last in _contexts("u09.t08.s2"):
        assert "4/3" in s and "空气取1" in s
        depth = float(re.search(r"深度([\d.]+) m", s)[1])
        radius = float(_magnitude(_final(row), "m"))

        def can_escape(distance):
            return (4 / 3) * distance / math.hypot(depth, distance) < 1

        assert can_escape(radius - 0.005)
        assert not can_escape(radius + 0.005)
        _wrong_choice(last, "所有方向都能透出", "hp_tir_dense_to_rare_invert")


def test_thin_film_two_phase_reversals_give_first_minimum():
    for s, row, last in _contexts("u09.t11.s1"):
        assert "1.60" in s and "1.25" in s and "反射极小" in s
        wavelength = int(re.search(r"设计波长(\d+) nm", s)[1])
        thickness = _magnitude(_final(row), "nm")
        path_difference = 2 * Fraction(5, 4) * thickness
        assert path_difference / wavelength == Fraction(1, 2)
        _wrong_choice(last, f"{wavelength / 2.5:g} nm", "hp_wave_interf_path_diff_err")


def test_ampere_rail_inclusive_static_limit_and_forbidden_tension():
    phases = set()
    for stem, row, last in _contexts("u10.t01.s3"):
        assert "重10 N" in stem and "正弦0.6" in stem and "最大静摩擦力2 N" in stem
        field_force = int(re.search(r"安培力(\d+) N", stem)[1])
        need = 6 - field_force
        phases.add(need)
        if abs(need) > 2:
            result = "不能静止，将" + ("下滑" if need > 0 else "上滑")
        elif need == 0:
            result = "静摩擦为零"
        else:
            result = f"静摩擦向{'上' if need > 0 else '下'}{abs(need)}N"
        assert _plain(_final(row)) == result
        if abs(need) == 2:
            _wrong_choice(
                last, "不能静止，将" + ("下滑" if need > 0 else "上滑"), "hp_static_vs_kinetic_fric"
            )
    assert phases == set(range(-3, 4))
    forces = set()
    for stem, row, last in _contexts("u10.t06.s4"):
        assert "法向分量为8 N" in stem and "因数0.25" in stem
        if "磁力为零" in stem:
            outward = 0
        else:
            sign, number = re.search(r"向([外内])(\d+) N", stem).groups()
            outward = int(number) * (1 if sign == "外" else -1)
        forces.add(outward)
        friction = _magnitude(_final(row), "N")
        normal = friction * 4
        excess = normal + outward - 8
        assert normal >= 0 and excess >= 0 and normal * excess == 0
        if excess:
            assert "释放后的瞬间" in stem
            _wrong_choice(last, f"{float(excess / 4):g} N", "domain_boundary_omitted")
    assert forces == {-4, 0, 4, 8, 10}


def test_crossed_fields_minimum_on_velocity_circle():
    minima = set()
    for s, row, last in _contexts("u10.t06.s3"):
        assert "向下" in s and "向里" in s and "向右的漂移速率为4 m/s" in s
        u = v = 0
        if "静止释放" not in s:
            direction, speed = re.search(r"向([上下左右])(\d+) m/s", s).groups()
            x, y = {"上": (0, 1), "左": (-1, 0), "右": (1, 0), "下": (0, -1)}[direction]
            u, v = x * int(speed), y * int(speed)
        radius = math.hypot(u - 4, v)
        expected = _magnitude(_final(row), "m/s")
        assert expected == abs(radius - 4)
        minima.add(expected)
        if radius:
            tip = _wrong_choice(last, f"{radius + 4:g} m/s", "formula_misapplied")
            assert "最小" in tip and "最大" in tip
        else:
            assert u == 4 and v == 0 and expected == u
    assert minima == {0, 1, 2, 3, 4}


def test_regional_flux_orientation_and_square_centimetres():
    readings = set()
    for s, row, last in _contexts("u10.t07.s1"):
        assert "30 cm²、20 cm²" in s and "纸面向外为正" in s
        fields = [
            int(x) * (1 if sign == "正" else -1) for sign, x in re.findall(r"(正|负)(\d+)", s)
        ]
        if len(fields) == 1:
            assert "均为" in s
            fields *= 2
        a, b = fields
        phi = _magnitude(_final(row), "mWb")
        readings.add(phi)
        assert phi / 1000 == Fraction(30 * a + 20 * b, 10000)
        _wrong_choice(
            last, f"{-phi if phi else abs(3 * a) + abs(2 * b)} mWb", "hp_vector_sign_unassigned"
        )
        if phi:
            _wrong_choice(last, f"{phi * 100} mWb", "hp_dim_homogeneity_exp_err")
        else:
            _wrong_choice(last, f"{300 * a + 2 * b} mWb", "hp_dim_homogeneity_exp_err")
    assert readings == {-5, -1, 0, 1, 5}


def test_capacitor_rail_signed_current_from_charge_balance():
    currents = set()
    for s, row, last in _contexts("u10.t13.s1"):
        assert "磁场2 T" in s and "轨距0.5 m" in s and "电容20 mF" in s and "向右为正" in s
        current = _magnitude(_final(row), "mA") / 1000
        currents.add(current)
        if "匀速" in s:
            assert current == 0
            _wrong_choice(last, "-20 mA", "hp_cap_it_area_q_err")
        else:
            duration, u, v = map(int, re.search(r"(\d+) s内从(-?\d+)匀变到(-?\d+) m/s", s).groups())

            def charge(speed):
                return Fraction(20, 1000) * 2 * Fraction(1, 2) * speed

            assert current * duration + charge(u) == charge(v)
            _wrong_choice(last, f"{-int(1000 * current):+d} mA", "hp_vector_sign_unassigned")
            _wrong_choice(last, f"{int(10**6 * current):+d} mA", "hp_dim_homogeneity_exp_err")
    assert currents == {Fraction(n, 50) for n in range(-2, 3)}


def test_unequal_rails_flux_matching_and_net_impulse():
    ratios = set()
    for s, row, last in _contexts("u10.t13.s3"):
        assert "第一棒初速10 m/s" in s and "质量相同" in s and "第二棒静止" in s
        a, b = map(int, re.search(r"轨距比(\d+)比(\d+)", s).groups())
        ratios.add(Fraction(a, b))

        def balanced(answer):
            x, y = (
                float(x.removesuffix("m/s")) for x in _plain(answer).removeprefix("约").split("与")
            )
            return math.isclose(a * x, b * y, abs_tol=0.02) and math.isclose(
                b * (10 - x), a * y, abs_tol=0.02
            )

        assert [k for k, v in last["options"].items() if balanced(v)] == [last["expected_answer"]]
        x, y = map(int, re.findall(r"(\d+) m/s", _final(row)))
        assert x * x + y * y < 10**2 and (x + y == 10) == (a == b)
        if a != b:
            tip = _wrong_choice(last, "5 m/s与5 m/s", "hp_sys_mom_dir_component_miss")
            assert "系统" in tip and "合外力" in tip
    assert ratios == {1, 2, 3, Fraction(1, 2)}


def test_motional_sources_include_internal_resistance_and_polarity():
    # Currents follow KCL at the positive load terminal or KVL around
    # the series loop. Evaluate the full candidate on two different loads.
    expressions = {
        "2E/(R+2r)": lambda e, r, x: 2 * e / (x + 2 * r),
        "E/(R+r/2)": lambda e, r, x: e / (x + r / 2),
        "E/(R+r)": lambda e, r, x: e / (x + r),
        "E/(R+2r)": lambda e, r, x: e / (x + 2 * r),
        "2E/R": lambda e, r, x: 2 * e / x,
        "E/R": lambda e, r, x: e / x,
        "0": lambda e, r, x: 0,
    }
    seen = set()
    for i, row, _ in _cases(_senior_specs("u10.t10.s1")[2]):
        if i < 0:
            continue
        s = row["stem_zh_template"]
        last = row["steps"][-1]
        assert "内阻" in s and "正电阻" in s

        def residual(prompt, current, emf, internal, load):
            if "并联" in prompt:
                return current - 2 * (emf - current * load) / internal
            if "断开" in prompt:
                return emf - current * (internal + load)
            assert "串联" in prompt
            supply = 2 * emf if "同向" in prompt else 0
            return supply - current * (2 * internal + load)

        for emf, internal, load in [(8, 2, 4), (6, 4, 15)]:
            ok = []
            for key, answer in last["options"].items():
                current = expressions[_plain(answer)](emf, Fraction(internal), Fraction(load))
                if not residual(s, current, emf, internal, load):
                    ok.append(key)
            assert ok == [last["expected_answer"]]
        if "同向串联" in s:
            tip = _wrong_choice(last, "2E/R", "hp_internal_res_omitted")
            assert "内部" in tip
        seen.add(_plain(_final(row)))
    assert len(seen) == 4


def test_photoelectric_graph_slope_intercept_and_positive_threshold():
    # k=h or h/e. Both ideal lines intersect the same frequency axis.
    checked = 0
    for s, row, last in _contexts("u13.t02.s2"):
        assert "逸出功" in s and "动能单位为J" in s and "电压单位为V" in s
        assert "乙的逸出功为 $2W_0$" in s and "乙的实测量乘 3" in s
        target, second = _plain(_final(row)).split("，")
        dv = "/e" if "遏止电压" in s else ""
        if "斜率" in s:
            assert target == "h" + dv
            assert second == "3h" + dv
        elif "纵截距" in s:
            assert "外推" in s and target == "-W_0" + dv
            assert second == "-6W_0" + dv
        else:
            assert "横截距" in s and target == "W_0/h"
            assert second == "2W_0/h"
            tip = _wrong_choice(last, "-W_0/h，-2W_0/h", "sign_inversion")
            assert "截止频率" in tip and "符号" in tip
        checked += 1
    assert checked == 5


def test_asymmetric_half_waves_dissipate_as_rms():
    results = set()
    for s, row, last in _contexts("u11.t03.s3"):
        assert "各占半个周期" in s
        a, b = map(float, re.search(r"依次为([\d.]+) V和([\d.]+) V", s).groups())
        # Independent quadrature of Joule heat using a 1 ohm load.
        theta = [math.pi * (j + 0.5) / 128 for j in range(256)]
        v = [(a if x < math.pi else b) * math.sin(x) for x in theta]
        ms = math.fsum(x * x for x in v) / len(v)
        rms = float(_magnitude(_final(row), "V"))
        assert ms == pytest.approx(rms * rms, abs=1e-12)
        results.add(rms)
        _wrong_choice(last, f"约{max(a, b) / math.sqrt(2):.3g} V", "hp_ac_rms_non_sine_root2")
        _wrong_choice(last, f"{2 * rms:g} V", "formula_misapplied")
    assert results == {1, 2, 3, 4, 5}


def test_transmission_loss_includes_return_path_once():
    powers = set()
    for s, row, last in _contexts("u11.t06.s1"):
        assert "2000 V" in s and "往返共4 Ω" in s
        receive = int(re.search(r"接收电压有效值(\d+) V", s)[1])
        current = Fraction(2000 - receive, 4)
        loss = _magnitude(_final(row), "W")
        assert loss == 2000 * current - receive * current == 4 * current**2
        powers.add(loss)
        _wrong_choice(last, "1000000 W", "hp_grid_loss_u_vs_du_mix")
        if current:
            _wrong_choice(last, f"{float(current):g} W", "formula_misapplied")
            _wrong_choice(last, f"{float(loss / 2):g} W", "hp_circuit_series_parallel_eq_err")
        else:
            assert "空载" in s
    assert powers == {0, 25, 100, 225, 400}


def test_relay_comparator_samples_the_lower_branch_strictly():
    states = set()
    for s, row, last in _contexts("u11.t08.s3"):
        assert "6 V" in s and "高于3 V时吸合" in s and "常开" in s
        upper, lower = map(int, re.search(r"(\d+) kΩ与(\d+) kΩ", s).groups())
        voltage = Fraction(6 * lower, upper + lower)
        on = voltage > 3
        states.add((voltage, on))
        assert _plain(_final(row)) == f"{voltage}V，灯{'亮' if on else '灭'}"
        _wrong_choice(last, f"{voltage} V，灯{'灭' if on else '亮'}", "domain_boundary_omitted")
        if upper != lower:
            _wrong_choice(
                last, f"{6 - voltage} V，灯{'灭' if on else '亮'}", "hp_divider_vs_limiter_choice"
            )
    assert states == {(1, False), (2, False), (3, False), (4, True), (5, True)}


def test_closed_gas_uses_kelvin_and_includes_hose():
    for s, row, last in _contexts("u12.t04.s1"):
        assert "100 kPa" in s and "26.85 ℃" in s and "体积2 L" in s
        initial = Fraction("26.85") + Fraction("273.15")
        pressure, volume = 100, Fraction(2)
        if "等容" in s:
            pressure = int(re.search(r"升压到(\d+) kPa", s)[1])
        else:
            volume = Fraction(re.search(r"(?:至|到)([\d.]+) L", s)[1])
            if "等温" in s:
                pressure = 200 / volume
            else:
                assert "等压" in s
        temp = _magnitude(_final(row), "K")
        assert pressure * volume / temp == 200 / initial
        wrong = (
            Fraction("26.85")
            if "等温" in s
            else Fraction("26.85") * temp / initial + Fraction("273.15")
        )
        _wrong_choice(
            last,
            f"{float(wrong):.4f}".rstrip("0").rstrip(".") + " K",
            "hp_gas_temp_celsius_vs_kelvin",
        )
    for s, row, last in _contexts("u12.t03.s4"):
        assert "3000 kPa·mL" in s and "不含胶管" in s
        p, v = map(int, re.search(r"压强(\d+) kPa，读数(\d+) mL", s).groups())
        residual = _magnitude(_final(row), "mL")
        assert residual > 0 and p * (v + residual) == 3000
        _wrong_choice(last, f"{v + residual} mL", "domain_boundary_omitted")
        _wrong_choice(last, f"{2 * v + residual} mL", "formula_misapplied")


def test_piston_transition_uses_final_temperature_not_the_rise():
    for s, row, last in _contexts("u12.t06.s4"):
        assert "初温300 K" in s and "体积2 L" in s and "外载恒定" in s
        limit = Fraction(re.search(r"止挡处体积为([\d.]+) L", s)[1])
        temp = _magnitude(_final(row), "K")

        def stop_pressure_ratio(t):
            return max(1, 2 * t / (300 * limit))

        assert temp > 300 and 2 * temp == 300 * limit
        assert stop_pressure_ratio(temp - 1) == stop_pressure_ratio(temp) == 1
        assert stop_pressure_ratio(temp + 1) > 1
        tip = _wrong_choice(last, f"{temp - 300} K", "formula_misapplied")
        assert "升温量" in tip and "绝对温度" in tip
    ut = _senior_specs("u12.t06.s4")[1]["unseen_transfer"]
    s = ut["stem_zh"]
    assert all(token in s for token in ("300 K", "100 kPa", "10 cm²", "360 K"))
    force = _magnitude(_final(ut), "N")
    assert force / (Fraction(10, 10**4)) + 100000 == 100000 * Fraction(360, 300)


def test_work_on_gas_and_refrigerator_heat_rejection():
    seen = set()
    for s, row, last in _contexts("u12.t08.s1"):
        assert "外界做功为正" in s and "100 J" in s and "40 J" in s
        heat = 100 if "吸热" in s else -100
        outward = 40 if "对外做功" in s else -40
        seen.add((heat, outward))
        assert _magnitude(_final(row), "J") + outward == heat
        _wrong_choice(last, f"{heat + outward:+d} J", "hp_thermo_first_law_sign")
        _wrong_choice(last, f"{-heat - outward:+d} J", "sign_inversion")
        _wrong_choice(last, f"{heat:+d} J", "formula_misapplied")
    assert len(seen) == 4
    for s, row, last in _contexts("u12.t08.s3"):
        assert "270 K和300 K" in s and "冷端吸收300 J" in s
        work = int(re.search(r"输入功为(\d+) J", s)[1])
        hot = _magnitude(_final(row), "J")
        assert hot - 300 == work
        assert hot / 300 - Fraction(300, 270) >= 0
        _wrong_choice(last, f"{300 - work} J", "hp_thermo_first_law_sign")


def test_ensemble_counts_downward_transitions_inside_accepted_levels():
    counts = set()
    for s, row, last in _contexts("u13.t05.s2"):
        assert "一群氢原子" in s and "忽略选择定则" in s
        first, lo, hi = map(
            int, re.search(r"从第(\d+)级开始，(?:只)?统计(\d+)至(\d+)级", s).groups()
        )
        assert hi == first
        energy = [-Fraction(1, n * n) for n in range(lo, hi + 1)]
        lines = {upper - lower for lower, upper in combinations(energy, 2)}
        assert min(lines) > 0 and len(lines) == int(_plain(_final(row)).removesuffix("种"))
        counts.add(len(lines))
        _wrong_choice(last, f"{hi - lo}种", "hp_bohr_group_vs_single_lines")
        other = {b - a for a, b in combinations((energy[1:] if lo == 1 else [-1, *energy]), 2)}
        _wrong_choice(last, f"{len(other)}种", "domain_boundary_omitted")
    assert counts == {3, 6, 10, 15}


def test_activity_is_an_expected_rate_and_binding_energy_a_mean():
    observed = set()
    for s, row, last in _contexts("u13.t06.s3"):
        assert "背景已扣除" in s and "800次" in s
        period, elapsed = map(Fraction, re.search(r"半衰期([\d.]+) h，经历([\d.]+) h", s).groups())
        rate = int(_plain(_final(row)).removesuffix("次"))
        n = elapsed / period
        assert n.denominator == 1 and rate * 2 ** int(n) == 800
        observed.add(n)
        _wrong_choice(last, "无法预报平均计数率", "hp_half_life_micro_single_atom")
        _wrong_choice(last, f"{rate * 2}次", "formula_misapplied")
    assert observed == {1, 2, 3, 4}
    for s, row, last in _contexts("u13.t07.s1"):
        assert "核子总数和总结合能" in s
        n, total = map(int, re.search(r"分别为(\d+)、(\d+) MeV", s).groups())
        mean = _magnitude(_final(row), "MeV")
        assert abs(total - n * mean) < Fraction(n, 20)
        _wrong_choice(last, f"{total} MeV", "hp_binding_energy_per_nucleon")
        _wrong_choice(last, f"{round(1000 * total / n)} MeV", "hp_si_base_unit_mix")


@pytest.mark.parametrize("subject", SUBJECTS)
def test_bilingual_options_avoid_absolute_cues_in_all_template_branches(subject):
    for kid, generate in KC_TEMPLATE_REGISTRY.items():
        if not kid.startswith(subject + "."):
            continue
        stems = []
        for transfer in (False, True):
            current = set()
            for seed, item in _reachable_examples(generate, transfer):
                where = (kid, seed, transfer)
                current.add(item.stem_zh)
                for index, correct in enumerate((item.correct_zh, item.correct_en)):
                    labels = [correct] + [d[index] for d in item.distractors]
                    _choice_set(labels, where)
                    assert not any("always" in x.casefold() for x in labels), (where, labels)
                    assert not any("**" in x for x in labels), (where, labels)
                for line in (
                    item.stem_zh,
                    item.stem_en,
                    *item.steps_zh,
                    item.explanation_zh,
                    item.explanation_en,
                ):
                    assert "**" not in line and "{{" not in line, (where, line)
            assert current
            stems.append(current)
        assert not stems[0] & stems[1], kid


def test_static_contact_can_transfer_energy_without_slip():
    # A horizontal belt speeds up from rest. Both contact points have
    # the same speed, yet static friction transfers energy to the block.
    mass, acceleration, seconds = 2, 1, 3
    x = Fraction(acceleration * seconds**2, 2)
    force = mass * acceleration
    capacity = Fraction(1, 4) * mass * 10
    assert force < capacity
    assert force * x == Fraction(mass * (acceleration * seconds) ** 2, 2) > 0
    assert force * (x - x) == 0
    for seed, item in _reachable_examples(KC_TEMPLATE_REGISTRY["h_phys.u05.t05.s1"], False):
        zh, en, code = next(d for d in item.distractors if "传送带" in d[0])
        assert "不打滑" in zh and "belt" in en and "slipping" in en, seed
        assert code == "domain_boundary_omitted"
        assert "传递能量" in item.explanation_zh and "static friction" in item.explanation_en
        assert "理想弹簧" in item.correct_zh and "ideal spring" in item.correct_en


def test_helical_speed_is_invariant_while_the_wire_can_do_work():
    for seed, item in _reachable_examples(KC_TEMPLATE_REGISTRY["h_phys.u10.t02.s2"], False):
        initial = int(re.search(r"速率 \$(\d+)", item.stem_zh)[1])
        for label in (item.correct_zh, item.correct_en):
            assert str(initial) in label, (seed, label)
        assert "恒为零" in item.correct_zh and "stays zero" in item.correct_en
        assert "可以做功" in item.correct_zh and "can do work" in item.correct_en
        # With B along positive z, an oblique v keeps nonzero z and
        # flips both transverse components after half a turn.
        vx, vy = Fraction(initial, 3), Fraction(initial * 2, 3)
        vz = Fraction(initial * 2, 3)
        for sign in (-1, 1):
            x, y = sign * vx, sign * vy
            assert x * x + y * y + vz * vz == initial**2
            assert x * y + y * (-x) == 0
        # For current along x, B along z and wire velocity along -y.
        current, length, b, speed = 3, Fraction(1, 2), 2, 4
        assert (-current * length * b) * (-speed) == 12


def test_intact_spring_and_removed_spring_have_distinct_instant_limits():
    branch = _followup("h_phys.u03.t08.s3", "s2", "hp_spring_vs_rope_cut")
    assert all(x in branch for x in ("有形变", "仍连接", "完好", "移除", "剪断"))
    _, _, trap = _senior_specs("u03.t08.s3")
    measured = set()
    for i, row, _ in _cases(trap):
        if i < 0:
            continue
        s = row["stem_zh_template"]
        assert "等质量" in s
        # Forces in units of mg. Positive points upward. Before release
        # the spring supports just the lower sphere, the top cord supports both.
        removed = "移除连接弹簧" in s
        cut = "剪顶部绳" in s
        pull = int("突然施加" in s)
        spring = int(not removed)
        tension = 0 if cut else 1 + spring
        upper = tension - 1 - spring
        lower = spring - 1 - pull
        assert upper + lower == tension - 2 - pull
        acceleration = lower if "求下球" in s else upper
        assert (
            _plain(_final(row))
            == {0: "为零", -1: "向下且大小为g", -2: "向下且大小为2g"}[acceleration]
        )
        measured.add((removed, cut, pull, acceleration))
    assert len(measured) == 5


def test_isolated_charge_and_finite_resistance_switching_are_different():
    q = _followup("h_phys.u07.t09.s3", "s1", "hp_cap_const_q_vs_u")
    assert all(token in q for token in ("隔离", "漏电", "改变板距", "充放电通路", "刚切换", "稳态"))
    # In the isolated comparison, a doubled plate gap halves C at
    # fixed Q. In the transfer the resistor supplies a discharge path.
    capacitance = Fraction(8, 10**6)
    charge = capacitance * 12
    assert charge / (capacitance / 2) == 24
    transfer = _senior_specs("u07.t09.s3")[2]["unseen_transfer"]
    s = transfer["stem_zh"]
    assert "12 V" in s and "5 Ω" in s
    assert "刚接通放电回路" in transfer["steps"][-1]["prompt_zh"]
    current = _magnitude(_final(transfer), "A")
    assert current * 5 == 12
    assert _grade(transfer["steps"][-1], H, "0").is_correct is False


def test_particle_entry_chord_distinguishes_major_and_minor_arcs():
    q = _followup("h_phys.u10.t04.s1", "s2", "hp_mag_circle_center_geom_err")
    assert all(token in q for token in ("切线", "弦", "2倍", "哪段弧", "边界"))
    for theta in (30, 60, 90, 120, 150, 180, 210, 270, 300, 330):
        # Launch tangent upwards from (1,0). The same unsigned angle
        # occurs for the short and the long arc cut by a line.
        a = math.radians(theta)
        x, y = math.cos(a) - 1, math.sin(a)
        acute = math.acos(abs(y) / math.hypot(x, y))
        assert math.degrees(2 * acute) == pytest.approx(min(theta, 360 - theta))
        if theta > 180:
            assert 2 * acute < a


def _trap_rows(suffix):
    for i, row, raw in _cases(_senior_specs(suffix)[2]):
        if i >= 0:
            yield row["stem_zh_template"], _plain(_final(row)), row["steps"][-1], raw


def test_action_pair_requires_reciprocal_agents_not_only_equal_tension():
    # One taut cord has equal tension at both ends. The reciprocal
    # of (cord, car A) is (car A, cord), never (cord, car B).
    interactions = {
        "球拍打球": (("拍", "球"), ("球", "拍")),
        "桌对书": (("桌", "书"), ("地球", "书")),
        "甲推乙": (("甲", "乙"), ("乙", "丙")),
        "轻绳分别": (("绳", "车甲"), ("绳", "车乙")),
        "磁铁吸": (("磁铁", "铁片"), ("铁片", "磁铁")),
    }
    checked = set()
    for stem, answer, last, _ in _trap_rows("u02.t05.s1"):
        (label,) = [z for z in interactions if z in stem]
        (a, b), (c, d) = interactions[label]
        if (a, b) == (d, c):
            assert answer.startswith("是同一相互作用")
        elif b == d:
            assert "都作用于同一物体" in answer
        elif a == c:
            assert "同一施力者" in answer
            assert all("涉及不同的相互作用对象" not in v for v in last["options"].values())
            q = _wrong_choice(last, "不是，两力的受力者都是绳", "hp_fbd_missing_force")
            assert "谁对谁" in q
        else:
            assert "不同的相互作用对象" in answer
        checked.add(label)
    assert checked == set(interactions)


def test_force_polygon_inner_angle_uses_the_reversed_first_vector():
    ((stem, answer, last, _),) = [
        case for case in _trap_rows("u02.t10.s4") if "闭合三角形" in case[0]
    ]
    theta, drawn = map(int, re.findall(r"(\d+)°", stem))
    for x in (40, 90, theta):
        angle = math.radians(x)
        first = (-1, 0)
        second = (math.cos(angle), math.sin(angle))
        inside = math.degrees(math.acos(sum(a * b for a, b in zip(first, second, strict=True))))
        assert math.isclose(inside + x, 180)
    assert drawn == theta == 120 and math.isclose(inside, 60)
    assert "把力夹角直接当作内角" in answer
    q = _wrong_choice(last, "应按三力平分整周来确定三个内角", "domain_boundary_omitted")
    assert "首尾相接" in q


def test_current_contact_is_distinct_from_the_prediction_of_separation():
    cases = list(_trap_rows("u03.t07.s4"))
    assert len(cases) == 5
    (positive,) = [case for case in cases if "推力为3 N" in case[0]]
    _, answer, last, _ = positive
    assert "正压力" in answer
    assert all("不能凭此确定随后" not in v for v in last["options"].values())
    prompt = _wrong_choice(last, "两块已失去接触", "domain_boundary_omitted")
    assert "当前间距" in prompt and "随后" in prompt

    # Two 1 kg blocks with no initial gap or relative velocity.
    # Freely accelerating front faster => gap. Rear faster => compression.
    def after(af, ar):
        pressure = max(0, Fraction(ar - af, 2))
        return pressure, Fraction(af + pressure - ar + pressure, 2)

    assert after(0, 6) == (3, 0)
    assert after(2, 0) == (0, 1)
    assert after(0, 0) == (0, 0)
    for stem, answer, _, _ in cases:
        if "未给后续" in stem or "仅知" in stem:
            assert "不能凭此确定随后" in answer


def test_inclined_exit_is_never_a_horizontal_launch_at_nonzero_speed():
    records = list(_trap_rows("u04.t02.s1"))
    assert len(records) == 4
    for stem, answer, last, _ in records:
        assert "沿出口切线" in stem
        if "斜向上" in stem:
            assert answer == "引入竖直初速"
            assert "改变了水平初速" not in last["options"].values()
            q = _wrong_choice(
                last, "只可能改变水平分量，离槽速度仍然水平", "hp_projectile_vx_vy_mix"
            )
            assert "水平" in q and "竖直" in q
            for deg in (1, 30, 60, 89):
                a = math.radians(deg)
                # Hold total speed or the horizontal component fixed.
                for v in (4, 4 / math.cos(a)):
                    assert v * math.sin(a) > 0
                    assert math.isclose(v * math.cos(a), 4) == (v > 4)
        elif "更高释放点" in stem:
            assert "部分实验" in stem and answer == "改变了水平初速"
        elif "平移记录纸" in stem:
            assert "部分实验" in stem and "不同原点" in answer
        else:
            assert "摩擦稳定" in stem and "可比性" in answer


def test_flash_spacing_checks_gravity_before_inferring_the_release_point():
    counts = Counter()
    for stem, answer, last, _ in _trap_rows("u04.t02.s2"):
        if "水平走" in stem:
            a, b = map(int, re.findall(r"水平走(\d+)", stem))
            assert b == 2 * a and answer == "不是等时取点"
            assert all("首点为抛出点" not in v for v in last["options"].values())
            counts["gap"] += 1
            continue
        dt, a, b = map(
            Fraction, re.search(r"间隔([\d.]+) s.*下降(\d+) cm、(\d+) cm", stem).groups()
        )
        # Positions in cm, time in s. Difference of two midpoint velocities.
        g = (b / dt - a / dt) / dt
        if g != 1000:
            assert g == 500 and "加速度不符" in answer
            counts["gravity"] += 1
        else:
            t0 = a / dt / g - dt / 2
            assert t0 >= 0 and g * (t0 + 3 * dt / 2) * dt == b
            assert ("首点为抛出点" in answer) == (t0 == 0)
            assert ("飞行途中" in answer) == (t0 > 0)
            counts["valid"] += 1
    assert counts == {"gap": 1, "gravity": 1, "valid": 3}


def test_top_of_loop_distinguishes_unilateral_support_and_local_contact():
    seen = set()
    for stem, answer, step, _ in _trap_rows("u04.t08.s1"):
        # Positive downward. Constraint force = mv^2/R - mg.
        if "轻绳" in stem or "绳系" in stem:
            ratio = Fraction(1, 2) if "一半" in stem else 1
            tension = ratio - 1
            assert ("不能维持" in answer) == (tension < 0)
            assert ("绳力恰为零" in answer) == (tension == 0)
            assert all("杆" not in x and "凸面" not in x for x in step["options"].values())
            seen.add(("cord", tension))
        elif "凸拱桥" in stem:
            assert "两倍" in stem and "凸面接触不能维持" in answer
            seen.add(("bridge", 1 - 2))
        else:
            assert "刚杆" in stem and "静止" in stem and "支持" in answer
            seen.add(("rod", 0 - 1))
    assert len(seen) == 4


def test_uniform_lift_and_work_of_gravity_do_not_share_a_system_boundary():
    ((_, answer, last, raw),) = [z for z in _trap_rows("u05.t05.s1") if "电机" in z[0]]
    assert "漏掉外部驱动功" in answer
    assert "将动能变化当成机械能变化" not in last["options"].values()
    m, g, v, dt = 3, 10, 2, 4
    work_gravity = -m * g * v * dt
    drive = m * g * v * dt
    assert work_gravity + drive == 0 and drive > 0
    assert all(word in raw["proof"] for word in ("动能不变", "势能", "输入"))
    q = _wrong_choice(last, "只要动能不变，机械能就不会改变", "hp_kinetic_thm_frame_err")
    assert "动能" in q and "机械能" in q


def test_only_distance_weighted_friction_accounts_for_the_whole_path():
    cases = list(_trap_rows("u05.t04.s3"))
    distance = (2, 4)
    forces = (3, 6)
    loss = sum(x * f for x, f in zip(distance, forces, strict=True))
    average = Fraction(loss, sum(distance))
    assert average != Fraction(sum(forces), 2)
    assert loss / average == sum(distance)
    assert (loss + 15) / average != sum(distance)
    assert len(cases) == 5
    for stem, answer, last, _ in cases:
        if "是物重" in stem:
            assert "其他力" in answer
            assert all("缺少全程适用" not in opt for opt in last["options"].values())
        elif "非弹性碰撞" in stem:
            assert "额外损失" in answer
        elif "只给了" in stem:
            assert "全程适用" in answer
        else:
            assert answer == "可以"


def test_drive_energy_and_pair_work_in_a_moving_belt_contact():
    # A 2 kg block speeds up from 1 to 3 m/s in 2 s under 2 N friction.
    # The belt runs at 4 m/s. The drive keeps it steady.
    dx_block = (1 + 3) * 2 // 2
    dx_belt = 4 * 2
    work_on_block = 2 * dx_block
    work_on_belt = -2 * dx_belt
    heat = 2 * (dx_belt - dx_block)
    assert work_on_block == 3**2 - 1**2
    assert work_on_block + work_on_belt == -heat < 0
    assert -work_on_belt == work_on_block + heat
    cases = list(_trap_rows("u05.t08.s2"))
    assert len(cases) == 5
    for stem, answer, _, raw in cases:
        if "同向" in stem:
            assert "少计另一面" in answer and "正功" in raw["proof"] and "负功" in raw["proof"]
        elif "电机" in stem:
            assert "忽略外部能量输入" in answer and "系统机械能的增量" in raw["proof"]
        elif "原路滑回" in stem:
            assert "用位移代替" in answer
        else:
            assert answer == "结论合理"


def test_shell_neutrality_and_grounding_are_different_boundary_conditions():
    cases = list(_trap_rows("u06.t03.s2"))
    assert len(cases) == 4
    for stem, answer, step, _ in cases:
        if "开着大窗口" in stem:
            assert "不能直接" in answer
        elif "只有壳外" in stem:
            assert "受保护" in answer
            assert "外部有由壳电荷重排造成的场" not in step["options"].values()
        else:
            # With a positive source in the cavity the shell has -q
            # on its inner wall. Ground can supply that charge.
            q = 2
            net_shell = 0 if "不接地" in stem else -q
            outer = net_shell - (-q)
            assert ("外部也无场" in answer) == (outer == 0)
            assert ("重排造成的场" in answer) == (outer > 0)


def test_zero_potential_and_zero_axial_slope_do_not_determine_the_full_field():
    # phi = x + 2y and phi = 2y at the origin.
    # Both potentials vanish, only one has vanishing x derivative.
    def field(ax, ay):
        def phi(x, y):
            return ax * x + ay * y

        assert phi(0, 0) == 0
        return phi(0, 0) - phi(1, 0), phi(0, 0) - phi(0, 1)

    assert field(1, 2) == (-1, -2)
    assert field(0, 2) == (0, -2)
    cases = list(_trap_rows("u06.t06.s1"))
    assert len(cases) == 5
    for stem, answer, last, _ in cases:
        if "某点电势为零" in stem:
            assert "把零电势等同于零场" in answer
            assert "没有排除垂直分量" not in last["options"].values()
        elif "切线水平" in stem:
            assert ("推理充分" in answer) == ("另知场沿轴" in stem)
        elif "斜率为负" in stem:
            assert answer == "推理充分"
        else:
            assert "变大方向" in answer


def test_finite_current_enforces_capacitor_voltage_continuity_not_current_continuity():
    ((stem, answer, last, raw),) = [z for z in _trap_rows("u06.t08.s1") if "6 V" in z[0]]
    assert "忽略自感" in stem and "非零" in stem
    assert "电压跳变" in answer
    # A precharged capacitor has zero current in an open circuit.
    # At t=0+ the resistor sees the initial voltage, current into
    # the initially positive plate is negative. No impulsive charge.
    r, c, u0 = 3, 0.01, 6

    def discharge(t):
        u = u0 * math.exp(-t / (r * c))
        return c * u, u, -u / r

    q0, u, i = discharge(0)
    assert q0 == c * u0 and u == u0 and i == -2
    for dt in (1e-3, 1e-6, 1e-9):
        q1, u1, i1 = discharge(dt)
        assert 0 < q0 - q1 <= abs(i) * dt
        assert u1 < u0 and abs(i1) < abs(i)
    assert "电压不能突变" in raw["proof"] and "电流却可" in raw["proof"]
    for text in (raw["proof"], last["why_zh"], last["hints"][-1]["prompt_zh"]):
        assert "有限电流不允许突变" not in text
    q = _wrong_choice(last, "一断电源电压就必定降到零", "hp_cap_const_q_vs_u")
    assert "电阻" in q and "电荷" in q


def test_meter_preconditions_and_isolation_are_checked_before_resistance():
    cases = list(_trap_rows("u07.t06.s1"))
    assert len(cases) == 4
    for stem, answer, last, _ in cases:
        if "密封盒" in stem:
            assert "不能拆开" in stem and "先停止" in answer
            assert all("断电隔离放电后用欧姆挡" not in opt for opt in last["options"].values())
            prompt = _wrong_choice(
                last, "盒子外面没有接线就能断定内部无源", "domain_boundary_omitted"
            )
            assert "储能" in prompt and "测阻" in prompt
        elif "电阻元件" in stem:
            assert "断电隔离放电" in answer
        elif "电势差" in stem:
            assert "电压挡并接" in answer
        else:
            assert "断电" in answer and "电流挡串联" in answer


def test_ammeter_half_deflection_requires_initial_full_scale_and_constant_current():
    cases = list(_trap_rows("u07.t11.s1"))
    assert len(cases) == 4
    # For a current source feeding a coil R in parallel with a box,
    # equal branch currents imply equal resistances. For a voltage
    # source with a series resistance rs, the half-reading condition
    # instead gives R_box = R / (1 + R/rs).
    coil, rs = 100, 900
    before = Fraction(1, rs + coil)
    box = Fraction(coil * rs, coil + rs)
    parallel = coil * box / (coil + box)
    total = 1 / (rs + parallel)
    assert total > before and total * parallel / coil == before / 2
    assert box == 90 < coil
    for stem, answer, _, _ in cases:
        if "理想恒流源" in stem:
            assert "恰好满偏" in stem and answer == "说法成立"
        elif "限流电阻" in stem:
            assert "增流" in answer
        elif "分压器" in stem:
            assert "电压回升" in answer
        else:
            assert "把半偏当成表内阻减半" in answer


def test_magnetic_force_uses_the_projected_length_once():
    ((stem, answer, last, raw),) = [z for z in _trap_rows("u07.t12.s1") if "30°" in z[0]]
    assert "实际全长" in stem and "有效长度" not in stem
    field, current, length = 0.4, 2, 0.3
    projection = length * math.sin(math.radians(30))
    force = field * current * projection
    assert math.isclose(force / (current * length), field / 2)
    assert math.isclose(force / (current * projection), field)
    assert "角度因子" in answer and "投影" in raw["proof"]
    q = _wrong_choice(last, "这样求得的数值是真实值的两倍", "hp_ampere_lhr_angle_err")
    assert "夹角" in q and "投影" in q


def test_zero_total_momentum_does_not_supply_a_direction_or_a_magnetic_hint():
    code = "hp_momentum_scalar_add"
    opposing = 2 * 3 + 2 * (-3)
    assert opposing == 0
    branch = _followup("h_phys.u08.t03.s1", "s2", code)
    assert "总动量的大小" in branch and "还能给它指定方向吗" in branch
    for tree in records(H, "trees"):
        for entry in tree["misconception_socratic_branches"]:
            assert "系统总动量指向哪边" not in entry["socratic_zh"]
    boss = next(r for r in records(H, "boss") if r["boss_id"] == "h_phys.u10.boss02")
    visited = 0
    for i, row, _ in _cases(boss["spec"]):
        if i < 0:
            continue
        stem = row["stem_zh_template"]
        if "180°" not in stem:
            continue
        last = row["steps"][-1]
        query = _wrong_choice(last, "动能和动量都不变", code)
        assert "动量" in query and "球" not in query
        assert "相反矢量" in _response(last)
        visited += 1
    assert visited > 0


def test_elastic_impact_of_an_approaching_target_may_reverse_the_heavier_ball():
    # Initial momenta cancel. In the center-of-mass system a 1D
    # elastic impact reverses both velocities.
    m1, m2, u1, u2 = 2, 1, 1, -2
    v1, v2 = -u1, -u2
    assert m1 * u1 + m2 * u2 == m1 * v1 + m2 * v2 == 0
    assert m1 * u1**2 + m2 * u2**2 == m1 * v1**2 + m2 * v2**2
    assert u1 - u2 == v2 - v1 > 0
    assert (m1 - m2) * u1 / (m1 + m2) > 0 > v1
    ((_, answer, _, raw),) = [z for z in _trap_rows("u08.t06.s4") if "甲较重" in z[0]]
    assert "质量轻重" in answer and "−2 m/s" in raw["proof"] and "−1 m/s" in raw["proof"]
    ((_, _, last, raw),) = [z for z in _trap_rows("u08.t06.s1") if "高速迎面" in z[0]]
    assert "目标球" in raw["proof"] and "地面系" in last["why_zh"]
    q = _wrong_choice(
        last, "目标球的碰前速度只影响相碰时间，不影响碰后速度", "hp_elastic_mass_ratio_rebound"
    )
    assert "靶球" in q


def test_enclosing_circle_center_need_not_be_the_mean_landing_coordinate():
    ((_, answer, _, raw),) = [z for z in _trap_rows("u08.t05.s1") if "最小圆" in z[0]]
    assert "算术平均" in answer
    values = list(map(Fraction, re.findall(r"(\d+(?:\.\d+)?) cm", raw["proof"])))
    *xs, center, mean = values
    assert len(xs) == 3
    assert center == (max(xs) + min(xs)) / 2
    assert mean == sum(xs) / len(xs) and center != mean


def test_nonzero_momentum_leaves_center_of_mass_energy_at_peak_compression():
    ((_, answer, last, _),) = [z for z in _trap_rows("u08.t07.s4") if "总动量非零" in z[0]]
    p = 3 * 4 + 1 * 0
    common = Fraction(p, 3 + 1)
    available = Fraction(3 * 4**2, 2) - 4 * common**2 / 2
    assert common == 3 and available == 6
    assert "整体平动动能" in answer
    q = _wrong_choice(last, "共速就一定是两物体都对地静止", "domain_boundary_omitted")
    assert "共速" in q and "对地速度" in q


def test_wave_delay_selects_a_direction_and_integer_cycles():
    seen = set()
    for stem, answer, _, raw in _trap_rows("u09.t05.s4"):
        d, period, delay = map(
            Fraction, re.search(r"相距(\d+) m.*周期(\d+) s.*过零后([\d.]+) s", stem).groups()
        )
        forward = [delay + n * period for n in range(4)]
        backward = [period - delay + n * period for n in range(4)]
        assert forward[0] == Fraction(1, 4) and backward[0] == Fraction(3, 4)
        assert set(forward).isdisjoint(backward)
        if "由乙向甲" in stem:
            assert "先后次序" in answer and "0.75 s" in raw["proof"]
            seen.add("reverse")
        if "只能为8" in stem:
            assert "整数周期" in answer and d / forward[0] == 8 and d / forward[1] < 8
            seen.add("cycles")
        if "1.6 m" in stem:
            assert d * period / forward[1] == Fraction("1.6")
            assert "1.25 s" in raw["proof"] and answer == "说法正确"
            seen.add("length")
    assert seen == {"reverse", "cycles", "length"}


def test_critical_angle_boundary_and_transmitted_ray_are_distinct():
    dense, rare = 1.50, 1.33
    critical = math.asin(rare / dense)
    assert critical > math.asin(1 / dense)
    assert dense * math.sin(critical - 0.001) < rare < dense * math.sin(critical + 0.001)
    assert math.isclose(dense * math.sin(critical) / rare, 1)
    cases = list(_trap_rows("u09.t08.s1"))
    assert len(cases) == 5
    for stem, answer, step, raw in cases:
        if "大于C" in stem:
            assert "超过临界" in answer and "实数折射角" in raw["proof"]
            q = _wrong_choice(
                step, "此时仍应画出与法线夹角大于直角的折射光线", "hp_refract_angle_interface_mix"
            )
            assert "法线" in q
        if "恰到C" in stem:
            assert answer == "判断正确" and "90°" in raw["proof"]
            assert "边界" in raw["proof"] and "人教版" in raw["proof"]


def test_inclined_plane_pendulum_uses_tangential_gravity():
    ((stem, answer, _, raw),) = [z for z in _trap_rows("u09.t03.s4") if "斜面" in z[0]]
    assert "静止光滑斜面" in stem and "30°" in stem and "沿面" in raw["proof"]
    # A projection on the downward tangent has a vertical component
    # sin(theta). Compare periods at equal length, not different amplitudes.
    tangent = (math.cos(math.pi / 6), -math.sin(math.pi / 6))
    g_eff = -10 * tangent[1]
    assert math.isclose(g_eff, 5) and math.isclose(math.sqrt(10 / g_eff), math.sqrt(2))
    assert "垂直斜面" in answer


def test_equal_accelerating_voltage_is_not_equal_ion_entry_speed():
    ((stem, answer, step, raw),) = [z for z in _trap_rows("u10.t05.s1") if "加速电压" in z[0]]
    assert "从静止" in stem and "进入磁场时的速率" in stem
    assert "同速与同电压" in answer and "入场速率的平方" in raw["proof"]
    field, distance = 6, 3
    # Same initial speed and same distance in an electrostatic field.
    speeds = []
    for charge, mass in [(1, 1), (1, 4)]:
        acceleration = charge * field / mass
        time = math.sqrt(2 * distance / acceleration)
        speed = acceleration * time
        assert math.isclose(mass * speed**2 / 2, charge * field * distance)
        speeds.append(speed)
    assert speeds == [6, 3]
    q = _wrong_choice(step, "加速电压相同就会给任意正离子相同的单位质量动能", "formula_misapplied")
    assert "质量" in q and "电荷量" in q
    ((_, answer, _, _),) = [z for z in _trap_rows("u10.t05.s1") if "半径相同" in z[0]]
    assert "电荷态" in answer
    # Magnetic analysis alone determines mass per unit charge.
    assert speeds[0] * 2 / (2 * 3) == speeds[0] * 1 / (1 * 3)


def test_velocity_selector_reversal_differs_from_charge_sign_change():
    field, velocity, magnetic = 6, 3, 2
    for charge in (-2, 1):
        assert charge * field - charge * velocity * magnetic == 0
        assert charge * field + charge * velocity * magnetic != 0
    items = list(_trap_rows("u10.t05.s1"))
    ((_, answer, _, raw),) = [z for z in items if "反向射入" in z[0]]
    assert "入射方向" in answer and "磁力反向" in raw["proof"]
    ((_, answer, _, raw),) = [z for z in items if "正、负离子" in z[0]]
    assert answer == "说法正确" and "同时反向" in raw["proof"]


def test_major_arc_time_and_focus_do_not_follow_from_chord_alone():
    ((stem, answer, _, raw),) = [z for z in _trap_rows("u10.t04.s1") if "优弧" in z[0]]
    minor = int(re.search(r"较小圆心角为(\d+)°", stem)[1])
    major = int(re.search(r"转角为(\d+)°", raw["proof"])[1])
    assert minor + major == 360 and Fraction(major, 360) == Fraction(5, 6)
    assert "劣弧" in answer
    # R=r=1, parallel to x, common exit (0,1), two different chord lengths.
    angles = []
    for y in (0, 0.5):
        x = -math.sqrt(1 - y * y)
        assert math.isclose(math.hypot(x, 1 - (y + 1)), 1)
        chord = math.hypot(x, 1 - y)
        angles.append(2 * math.asin(chord / 2))
    assert angles[1] < angles[0]
    ((_, answer, _, raw),) = [z for z in _trap_rows("u10.t04.s2") if "公共点" in z[0]]
    assert "空间聚焦" in answer and "角可以不同" in raw["proof"]


def test_relative_circle_speed_and_displacement_measure_different_extremes():
    drift, omega = 4, 2
    r = drift / omega
    for theta, target in [(0, 0), (math.pi, 2 * drift), (2 * math.pi, 0)]:
        velocity = (drift - drift * math.cos(theta), drift * math.sin(theta))
        assert math.isclose(math.hypot(*velocity), target, abs_tol=1e-12)
    assert r * (1 - math.cos(math.pi)) == 2 * r
    items = list(_trap_rows("u10.t06.s3"))
    assert len(items) == 4
    ((_, answer, _, raw),) = [z for z in items if "最大偏移" in z[0]]
    assert "直径" in answer and "竖直极点" in raw["proof"]
    ((_, answer, _, raw),) = [z for z in items if "最大速率" in z[0]]
    assert "漂移速率" in answer and "两倍" in raw["proof"]


def test_rod_electron_drift_and_vertical_projection_are_directed():
    ((_, answer, step, raw),) = [z for z in _trap_rows("u10.t08.s4") if "电子" in z[0]]
    current = (-1) * (-3)
    assert current > 0 and current * (-2) < 0
    assert "电子流" in answer and "向上的约定电流" in raw["proof"]
    assert "漂移" in _wrong_choice(
        step, "应按电子相对地面的运动直接规定沿棒电流", "hp_vector_sign_unassigned"
    )
    ((_, answer, _, raw),) = [z for z in _trap_rows("u10.t09.s3") if "等高" in z[0]]
    # v=+x, B=-z. Work per charge along a bent wire uses the net y displacement.
    rises = [3, -1, -2]
    assert 2 * 3 * sum(rises) == 0 < sum(map(abs, rises))
    assert "投影" in answer and "总投影为零" in raw["proof"]


def test_lamp_flash_requires_larger_pre_disconnect_coil_current():
    items = list(_trap_rows("u10.t11.s2"))
    assert len(items) == 4
    for coil_resistance, bright in [(2, True), (4, False), (8, False)]:
        lamp_resistance, source = 4, 8
        old = source / lamp_resistance
        after = -source / coil_resistance
        assert after * old < 0
        assert ((after**2 - old**2) * lamp_resistance > 0) == bright
    ((_, answer, _, raw),) = [z for z in items if "两支路原来电流相等" in z[0]]
    assert "把相等当作超过" in answer and "等大反向" in raw["proof"]
    ((_, answer, _, raw),) = [z for z in items if "直流电阻小于" in z[0]]
    assert answer == "结论成立" and "功率上升" in raw["proof"]


def test_capacitor_rod_current_depends_on_acceleration_even_at_zero_speed():
    # B=2, L=1, C=1/2, m=1. A constant force of 6 gives a=2.
    force, mass, b, length, c = 6, 1, 2, 1, Fraction(1, 2)
    a = force / (mass + c * (b * length) ** 2)

    def charge(t):
        return c * b * length * a * t

    dt = Fraction(1, 100)
    current = (charge(dt) - charge(-dt)) / (2 * dt)
    assert charge(0) == 0 and current == 2
    assert force - b * length * current == mass * a
    assert force * a / 2 == mass * a * a / 2 + charge(1) ** 2 / (2 * c)
    ((stem, answer, step, raw),) = [z for z in _trap_rows("u10.t13.s1") if "速度过零" in z[0]]
    assert "匹配" in stem and "忽略自感" in stem
    assert "瞬时静止" in answer and "变化率不为零" in raw["proof"]
    q = _wrong_choice(step, "杆速过零就要求电流也同时反向", "hp_vector_sign_unassigned")
    assert "电流符号" in q


def test_unequal_rails_share_charge_not_impulse_or_speed():
    # m1=m2=B=R=1. The motional EMF at late times tends to zero.
    l1, l2, u = 2, 1, 5
    q = Fraction(l1 * u, l1 * l1 + l2 * l2)
    v1, v2 = u - l1 * q, l2 * q
    assert l1 * v1 == l2 * v2 and v1 != v2
    assert u - v1 == 2 * v2 and (u - v1) / l1 == v2 / l2
    assert u != v1 + v2
    assert (u * u - v1 * v1 - v2 * v2) / 2 == Fraction((l1 * u) ** 2, 2 * (l1 * l1 + l2 * l2))
    ((stem, answer, step, raw),) = [z for z in _trap_rows("u10.t13.s3") if "冲量" in z[0]]
    assert "同一段" in stem and "电荷比例" in answer and "轨距" in raw["proof"]
    q = _wrong_choice(
        step, "相同磁场中，冲量的大小只能随通过的电荷量而变", "hp_ampere_lhr_angle_err"
    )
    assert "几何" in q


def test_falling_loop_equal_charge_but_different_heat_at_exit():
    # m=R=B=L=1, g=10. Entry is terminal. After free fall v0=12.
    # On exit dv/dt=10-v. Integrate v and v² over the same measured time.
    t = 0.1
    extra = 2 * (1 - math.exp(-t))
    height = 10 * t + extra
    final = 10 + 2 * math.exp(-t)
    assert 12 > final > 10
    q_in = 10 * (height / 10)
    q_out = -(10 * t + extra)
    assert math.isclose(q_in + q_out, 0)
    h_in = 10 * height
    h_out = 100 * t + 20 * extra + 2 * (1 - math.exp(-2 * t))
    assert h_out > h_in and math.isclose(h_out, 10 * height + (12**2 - final**2) / 2)
    ((_, answer, _, raw),) = [z for z in _trap_rows("u10.t13.s4") if "等热" in z[0]]
    assert "热量相等" in answer and "有限时间" in raw["proof"]


def test_ideal_capacitor_peak_is_distinct_from_charge_rate_peak():
    # q=CU sin(ωt). Integrating from a crest to the next crest transfers zero net charge.
    c, u, omega = 0.01, 3, 2
    q = c * u
    assert q > 0 and math.isclose(c * u * omega * math.cos(math.pi / 2), 0, abs_tol=1e-15)
    assert c * u * omega * math.cos(0) > 0 and c * u * math.sin(0) == 0
    items = list(_trap_rows("u11.t02.s1"))
    assert len(items) == 5
    ((_, answer, step, raw),) = [z for z in items if "此前一周期" in z[0]]
    assert "净流入量" in answer and "起始" in raw["proof"]
    query = _wrong_choice(
        step, "电荷量就是电流图下任意一段的面积，不需要起点", "hp_cap_it_area_q_err"
    )
    assert "面积" in query
    ((_, answer, _, raw),) = [z for z in items if "经过零点" in z[0]]
    assert answer == "说法成立" and "达到峰值" in raw["proof"]


def test_inductance_and_frequency_changes_use_separate_controls():
    def reactance(f, inductance, c):
        return 2 * math.pi * f * inductance, 1 / (2 * math.pi * f * c)

    x, y = reactance(50, 0.02, 0.001)
    assert (2 * x, y / 2) == reactance(100, 0.02, 0.001)
    assert (2 * x, y) == reactance(50, 0.04, 0.001)
    ((stem, answer, step, raw),) = [z for z in _trap_rows("u11.t02.s4") if "电感量" in z[0]]
    assert "频率加倍" in stem and "同一频率" in stem
    assert "感抗和容抗的频率趋势" in answer
    assert "感抗加倍" in raw["proof"] and "容抗减半" in raw["proof"]
    q = _wrong_choice(step, "变化得越快的电流引起的自感电动势越弱", "formula_misapplied")
    assert "电感量" in q and "频率加倍" in q
    assert "电流幅值" in q and "变化率" in q and "灯" not in q
    # A saved attempt may still carry the obsolete switch-off tag.
    saved = _followup(step["kc_id"], step["step_id"], "hp_self_induct_flash_cond_err")
    assert "电感量" in saved and "频率加倍" in saved and "自感电动势" in saved


def test_rms_experiment_holds_resistance_and_time_and_measures_positive_heat():
    items = list(_trap_rows("u11.t03.s1"))
    assert len(items) == 5
    for stem, _, _, _ in items:
        assert "正且恒定" in stem and "热量均为正" in stem and "整数倍" in stem
    ((_, answer, _, raw),) = [z for z in items if "2 s" in z[0]]
    assert "时间不相同" in answer and "根号二" in raw["proof"]
    assert math.isclose(math.sqrt(1 / 2) / math.sqrt(1 / 4), math.sqrt(2))
    ((_, answer, _, raw),) = [z for z in items if "方波" in z[0]]
    sine = [math.sqrt(2) * math.sin(j * math.pi / 8) for j in range(16)]
    square = [1] * 8 + [-1] * 8
    assert max(sine) > max(square)
    assert math.isclose(sum(a * a for a in sine), sum(a * a for a in square))
    assert "等峰" in answer and "峰值等于有效值" in raw["proof"]


def test_transmission_loss_ratio_depends_on_prescribed_power_or_load():
    def transfer(voltage, reflected_load):
        r = 2
        current = Fraction(voltage, r + reflected_load)
        assert voltage * current == current**2 * reflected_load + current**2 * r
        return voltage * current, current**2 * r

    power, loss = transfer(10, 8)
    assert transfer(20, 8) == (4 * power, 4 * loss)
    assert transfer(20, 38) == (power, loss / 4)
    items = list(_trap_rows("u11.t06.s1"))
    ((_, answer, step, raw),) = [z for z in items if "不限定" in z[0]]
    assert "固定发送功率" in answer and "四倍" in raw["proof"]
    q = _wrong_choice(
        step, "只有线阻随电压增大时才需要检查送出功率是否改变", "domain_boundary_omitted"
    )
    assert "固定" in q
    ((_, answer, _, raw),) = [z for z in items if "允许调整" in z[0]]
    assert answer == "合理" and "线路电流减半" in raw["proof"]


def test_voltage_bias_persists_and_relay_needs_state_in_the_dead_band():
    ((_, answer, _, raw),) = [z for z in _trap_rows("u11.t04.s3") if "固定低读" in z[0]]
    assert "系统偏差" in answer and "仍少0.1 V" in raw["proof"]
    true = Fraction(3)
    readings = [true - Fraction(1, 10) + Fraction(j, 100) for j in (-1, 0, 1)] * 10
    assert true - sum(readings) / len(readings) == Fraction(1, 10)

    def state(currents):
        on = False
        for current in currents:
            if current >= 5:
                on = True
            elif current <= 3:
                on = False
        return on

    assert not state([0, 4]) and state([0, 6, 4])
    ((_, answer, step, raw),) = [z for z in _trap_rows("u11.t08.s3") if "之间" in z[0]]
    assert "滞回" in answer and "原状态" in raw["proof"]
    q = _wrong_choice(
        step, "两阈值之间总保持释放状态，无需知道以前的状态", "domain_boundary_omitted"
    )
    assert "原来" in q


def test_transformer_risk_questions_stay_theoretical_and_distinguish_faults():
    items = list(_trap_rows("u11.t05.s4"))
    assert len(items) == 4
    for stem, answer, _, raw in items:
        assert "理论辨析" in stem
        if "开路" in stem:
            assert "电流互感器" in answer and "高电压" in raw["proof"]
            assert "不得用实物尝试" in raw["proof"]
        if "短路" in stem:
            assert "电压互感器" in answer and "过电流" in raw["proof"]
            assert "不得用实物尝试" in raw["proof"]


def test_brownian_sampling_does_not_supply_the_actual_distance():
    # Unobserved intermediate position, same two recorded endpoints.
    path = [(0, 0), (0, 3), (4, 0)]
    assert sum(math.dist(a, b) for a, b in zip(path[:-1], path[1:], strict=True)) == 8
    assert math.dist(path[0], path[-1]) == 4
    ((_, answer, step, raw),) = [z for z in _trap_rows("u12.t01.s1") if "拍照" in z[0]]
    assert "真实路径" in answer and "位移" in raw["proof"]
    q = _wrong_choice(step, "相邻记录点间的距离必等于这段时间的路程", "hp_disp_vs_dist_scalar_err")
    assert "照片" in q and "真实路线" in q


def test_oil_film_volume_grid_square_and_calibration_have_different_biases():
    area = 12 * 2**2
    volume = Fraction(1, 100)
    thickness = volume / area
    assert volume / (12 * 2) == 2 * thickness
    assert 10 * volume / area > thickness
    items = list(_trap_rows("u12.t01.s4"))
    ((_, answer, _, raw),) = [z for z in items if "边长" in z[0]]
    assert "面积倍率" in answer and "四倍" in raw["proof"] and "两倍" in raw["proof"]
    ((_, answer, step, raw),) = [z for z in items if "体积分数标错" in z[0]]
    assert "固定偏差" in answer and "同一比例" in raw["proof"]
    q = _wrong_choice(step, "已知总滴数就能抵消溶液浓度的固定误差", "hp_oil_film_pure_vol_conc")
    assert "体积分数" in q and "电流表" not in q


def test_temperature_increment_and_ratio_in_the_actual_thermal_traps():
    zero = Fraction("273.15")
    assert zero + 20 == Fraction("293.15") and (zero + 20) - zero == 20
    ratio = (zero + 20) / (zero + 10)
    assert 1 < ratio < 2 and round(float((ratio - 1) * 100), 1) == 3.5
    ((_, answer, step, raw),) = [z for z in _trap_rows("u12.t03.s1") if "温度增加" in z[0]]
    assert "零点差" in answer and "温升是20 K" in raw["proof"]
    q = _wrong_choice(step, "温差也应加上两温标零点之间的偏移量", "hp_gas_temp_celsius_vs_kelvin")
    assert "温度差" in q and "温度比" in q
    ((_, answer, _, raw),) = [z for z in _trap_rows("u12.t04.s1") if "10 ℃" in z[0]]
    assert "摄氏" in answer and "283.15" in raw["proof"]


def test_accelerated_liquid_column_uses_projected_weight_and_boundary_pressure():
    rho, g, length, cross = 1000, 10, 0.20, 0.0001
    mass = rho * cross * length
    pressure_drop = mass * g * math.sin(math.radians(30)) / cross
    assert math.isclose(pressure_drop, 1000)
    normal = rho * g * length
    accelerating = mass * (g + 2) / cross
    assert normal < accelerating
    upper = 100000 - normal
    assert upper < 100000
    items = list(_trap_rows("u12.t03.s2"))
    ((stem, answer, _, raw),) = [z for z in items if "相通" in z[0]]
    assert "下端与大气" in stem and "上端压强" in answer and "大气压小" in raw["proof"]
    ((_, answer, _, raw),) = [z for z in items if "匀加速" in z[0]]
    assert "加速度" in answer and "压强增大" in raw["proof"]


def test_syringe_dead_space_can_mimic_loss_without_any_leak():
    ((_, answer, step, raw),) = [z for z in _trap_rows("u12.t03.s4") if "认定装置漏气" in z[0]]
    volumes = [9, 5, 4]
    pressures = [Fraction(3000, v + 1) for v in volumes]
    assert len({p * (v + 1) for p, v in zip(pressures, volumes, strict=True)}) == 1
    x, y, z = [p * v for p, v in zip(pressures, volumes, strict=True)]
    assert x > y > z
    assert (x - z) / (pressures[2] - pressures[0]) == 1
    assert "唯一原因" in answer and "密封良好" in raw["proof"]
    q = _wrong_choice(step, "固定的胶管容积在两个乘积中一定会相消", "formula_misapplied")
    assert "总体积" in q and "约掉" in q


def test_pv_chord_equal_end_temperatures_and_limit_before_vertex():
    def state(v):
        return (5 - v) * v

    # Along p=5-V the slope is constant. T~pV peaks at V=5/2.
    assert state(1) == state(4) < state(2.5)
    assert state(1) < state(2) < state(2.5)
    assert state(3) > state(4) and (5 - 3 + 5 - 4) / 2 > 0
    ((_, answer, _, raw),) = [z for z in _trap_rows("u12.t05.s3") if "上下限" in z[0]]
    assert "顶点" in answer and "端点" in raw["proof"]


def test_gas_stop_can_only_press_and_releases_on_cooling():
    def equilibrium(temp):
        v = min(Fraction(temp, 400), 1)
        p = Fraction(120 * temp, 400) / v
        reaction = p - 120
        assert reaction >= 0 and reaction * (1 - v) == 0
        return p, v, reaction

    assert equilibrium(400) == (120, 1, 0)
    assert equilibrium(399)[1] < 1 and equilibrium(401)[2] > 0
    assert equilibrium(500) == (150, 1, 30)
    assert equilibrium(600) == (180, 1, 60)
    items = list(_trap_rows("u12.t06.s4"))
    ((stem, answer, _, raw),) = [z for z in items if "冷回" in z[0]]
    assert "足够缓慢" in stem and "可移动" in answer
    assert "作用力减到零" in raw["proof"] and "活塞下降" in raw["proof"]


def test_adiabatic_work_and_irreversible_heat_exchange_have_distinct_signs():
    q, w_on = 0, 50
    assert q + w_on > 0 and -w_on < 0
    ((stem, answer, _, raw),) = [z for z in _trap_rows("u12.t08.s1") if "压缩" in z[0]]
    assert "外界对气体做功为正" in stem and "等温" in answer and "温度上升" in raw["proof"]
    heat = 100
    assert Fraction(heat, 300) - Fraction(heat, 400) > 0
    assert Fraction(heat, 300) - Fraction(heat, 300) == 0
    ((_, answer, _, raw),) = [z for z in _trap_rows("u12.t08.s3") if "有限温差" in z[0]]
    assert answer == "成立" and "低温热库" in raw["proof"]


@pytest.mark.parametrize(
    ("suffix", "wrong", "code", "keyword", "second"),
    [
        [
            "u04.t01.s4",
            "把整根杆缩成一个质点，也能确定两端在转动中的各自速度",
            "hp_particle_model_ref_err",
            "参考系",
            "质点",
        ],
        [
            "u08.t08.s1",
            "若静止的弹簧装置释放，两块即使质量不同也必各得一半动能",
            "hp_elastic_pe_work_err",
            "弹簧",
            "质心",
        ],
        [
            "u09.t07.s1",
            "必须从空气射入玻璃才会全反射",
            "hp_tir_dense_to_rare_invert",
            "入射角",
            "正弦",
        ],
        [
            "u10.t13.s4",
            "感应磁场必须始终与外磁场反向，所以电流不会换向",
            "hp_lenz_induce_b_dir_err",
            "感应电流",
            "磁通量",
        ],
        [
            "u11.t02.s1",
            "电容越大，同一电压下极板上的电荷量就越小",
            "hp_cap_const_q_vs_u",
            "瞬时电压",
            "电荷量",
        ],
        [
            "u11.t05.s1",
            "增加负载支路会使理想变压器的副绕组内阻随之增大",
            "hp_internal_res_omitted",
            "绕组",
            "内阻",
        ],
        [
            "u12.t03.s2",
            "两个加速度的乘积与一个加速度和高度的乘积具有相同量纲",
            "hp_dim_homogeneity_exp_err",
            "单位",
            "密度",
        ],
    ],
)
def test_topic_distractors_keep_access_to_physical_followups(suffix, wrong, code, keyword, second):
    ((_, _, last, _),) = [
        case for case in _trap_rows(suffix) if wrong in case[2]["options"].values()
    ]
    question = _wrong_choice(last, wrong, code)
    assert keyword in question and second in question and "？" in question
    assert _plain(_response(last)) not in _plain(question)


def test_stopping_potential_slope_is_energy_slope_divided_by_charge():
    h, e = 6.62607015e-34, 1.602176634e-19
    work = 4.3 * e
    frequencies = (1.1 * work / h, 1.5 * work / h)
    energies = [h * f - work for f in frequencies]
    assert min(energies) > 0
    slope = (energies[1] - energies[0]) / (frequencies[1] - frequencies[0])
    assert math.isclose(slope, h)
    assert math.isclose(slope / e, h / e) and not math.isclose(slope, slope / e)
    ((stem, answer, step, raw),) = [z for z in _trap_rows("u13.t02.s2") if "斜率" in z[0]]
    assert "横轴为入射光频率" in stem and "最大初动能" in stem and "两种纵轴" in answer
    assert "元电荷之比" in raw["proof"]
    q = _wrong_choice(
        step, "两条直线横截距相同，就必定有相同的斜率", "hp_photoelectric_uc_nu_intercept"
    )
    assert "纵轴" in q and "横坐标" in q
    ((_, answer, _, raw),) = [z for z in _trap_rows("u13.t02.s1") if "若干电子伏" in z[0]]
    assert "电压单位" in answer and "能量单位" in raw["proof"]


def test_null_current_and_saturation_check_different_electron_populations():
    # Same rate of incident photons and quantum efficiency, different collection fractions.
    emitted = 1000 * Fraction(1, 4)
    assert emitted == 250 and emitted * 0 == 0 and emitted * 1 > 0
    ((_, answer, _, raw),) = [z for z in _trap_rows("u13.t02.s3") if "反向电压" in z[0]]
    assert "发射与收集" in answer and "返回" in raw["proof"]
    ((stem, answer, step, _),) = [z for z in _trap_rows("u13.t02.s4") if "调出负管压" in z[0]]
    assert "收集极接" in stem and "反向电压" in answer
    q = _wrong_choice(step, "滑片移到中点附近就能自动让管压换号", "hp_divider_vs_limiter_choice")
    assert "接点" in q
    ((_, answer, _, raw),) = [z for z in _trap_rows("u13.t02.s4") if "平台" in z[0]]
    assert "平台起点" in answer and "基本收集" in raw["proof"]


def test_photon_scattering_requires_vector_closure_and_nonzero_energy():
    # Natural units, electron rest energy and initial photon energy both one.
    # A right angle outgoing photon has energy 1/2, transverse recoil -1/2.
    electron_p = (1, -0.5)
    photon_p = (0, 0.5)
    assert tuple(x + y for x, y in zip(electron_p, photon_p, strict=True)) == (1, 0)
    assert math.hypot(*electron_p) + math.hypot(*photon_p) > 1
    assert math.isclose(math.sqrt(1 + math.hypot(*electron_p) ** 2) - 1, 1 - 0.5)
    ((_, answer, step, _),) = [z for z in _trap_rows("u13.t03.s2") if "斜向散射" in z[0]]
    assert "矢量和" in answer
    q = _wrong_choice(
        step, "末态两动量方向不同，也能把各自大小相加直接代替入射动量大小", "hp_momentum_scalar_add"
    )
    assert "反冲" in q and "矢量" in q


def test_single_atom_and_ensemble_line_counts_by_actual_cascade():
    # Enumerate all paths without re-excitation, in units of the ground-state ionization energy.
    cascades = ((4, 1), (4, 2, 1), (4, 3, 1), (4, 3, 2, 1))
    spectra = []
    for route in cascades:
        photons = [
            Fraction(1, end**2) - Fraction(1, start**2)
            for start, end in zip(route[:-1], route[1:], strict=True)
        ]
        assert sum(photons) == Fraction(15, 16)
        spectra.append(set(photons))
    assert len(set().union(*spectra)) == 6 and max(map(len, spectra)) == 3
    ((stem, answer, _, raw),) = [z for z in _trap_rows("u13.t05.s2") if "六种" in z[0]]
    assert "再激发" in stem and "原子群" in answer and "最多三步" in raw["proof"]
    ((_, answer, _, raw),) = [z for z in _trap_rows("u13.t05.s2") if "两个原子" in z[0]]
    assert "新谱线" in answer and "频率只有一种" in raw["proof"]


def test_bound_absorption_impact_and_ionization_have_different_thresholds():
    limit = Fraction("13.6")
    second = limit * (1 - Fraction(1, 4))
    third = limit * (1 - Fraction(1, 9))
    assert second < 11 < third < limit and 11 - second == Fraction("0.8")
    assert limit - second == Fraction("3.4")
    cases = list(_trap_rows("u13.t05.s3"))
    ((_, answer, _, raw),) = [z for z in cases if "11 eV" in z[0]]
    assert "只设下限" in answer and "匹配10.2 eV" in raw["proof"]
    ((_, answer, step, raw),) = [z for z in cases if "一定不能碰撞" in z[0]]
    assert "整份吸收" in answer and "0.8 eV" in raw["proof"]
    q = _wrong_choice(
        step, "自由电子必须把全部动能交给氢原子才能激发它", "hp_bohr_absorb_photon_vs_elec"
    )
    assert "散射电子" in q
    ((_, answer, _, raw),) = [z for z in _trap_rows("u13.t05.s4") if "第4级" in z[0]]
    assert "能级差" in answer
    gap = limit * (Fraction(1, 4) - Fraction(1, 16))
    assert gap == Fraction("2.55") and "2.55 eV" in raw["proof"] and "0.85 eV" in raw["proof"]


def test_survival_over_next_half_life_is_conditional_and_counting_requires_inventory():
    for age in [0, 1, 4, 23]:
        assert Fraction(1, 2 ** (age + 1)) / Fraction(1, 2**age) == Fraction(1, 2)
    # 80 original, 40 added after one half-life; observation after two.
    assert 80 / 4 + 40 / 2 == 40 and (80 + 40) / 4 != 40
    ((_, answer, step, raw),) = [z for z in _trap_rows("u13.t06.s3") if "补入" in z[0]]
    assert "补充" in answer and "每一批" in raw["proof"]
    q = _wrong_choice(
        step, "把后续补入的核全部加到初始时刻，统一按全程时长计算即可", "domain_boundary_omitted"
    )
    assert "补入" in q
    ((_, answer, _, raw),) = [z for z in _trap_rows("u13.t06.s3") if "至今" in z[0]]
    assert answer == "合理" and "二分之一" in raw["proof"]


# Some stored codes predate the current distractors. Direct retrieval of those
# codes must stay on the subject of the original KC, including after updates.
@pytest.mark.parametrize(
    "kid,code,model,observation,unrelated",
    [
        ("j_phys.u01.t02.s1", "jp_si_area_vol_unit_err", "车厢", "相对静止", "正方形"),
        ("j_phys.u02.t03.s1", "jp_speed_unit_unconverted", "横轴", "振动次数", "一小时"),
        ("j_phys.u03.t03.s1", "jp_white_vapor_gas_err", "熔化", "凝固", "水蒸气"),
        ("j_phys.u04.t04.s2", "jp_reflect_causal_order_err", "玻璃板", "蜡烛", "纸板"),
        ("j_phys.u05.t03.s2", "jp_ruler_zero_offset_miss", "实心", "体积", "空心"),
        ("j_phys.u06.t08.s3", "jp_spring_scale_two_ends", "弹力", "最低点", "两人"),
        ("j_phys.u07.t03.s2", "jp_atm_exist_suction_err", "总压强", "液体", "抽气"),
        ("j_phys.u07.t07.s2", "jp_buoyancy_sink_bottom_zero", "船间", "横向", "石块"),
        ("j_phys.u08.t05.s2", "jp_balance_nut_dir_swap", "杠杆", "力臂", "平衡螺母"),
        ("j_phys.u09.t08.s3", "jp_engine_stroke_valves_mix", "叶轮", "蒸汽", "活塞"),
        ("j_phys.u10.t01.s1", "jp_reading_parallax_div_err", "验电器", "金属箔", "标尺"),
        ("j_phys.u10.t05.s4", "jp_charge_create_proton_move", "电流表", "电压表", "摩擦"),
        ("j_phys.u11.t07.s3", "jp_joule_non_pure_r_err", "电热丝", "散热", "电机"),
        ("j_phys.u11.t10.s3", "jp_si_area_vol_unit_err", "氖管", "危险电压", "正方形"),
        ("j_phys.u12.t04.s2", "jp_charge_attract_current_err", "换向器", "电流方向", "自由移动"),
    ],
)
def test_j_retained_misconception_queries_stay_with_the_current_model(
    kid, code, model, observation, unrelated
):
    tree = tutor.get_tutor_tree(kid)
    (branch,) = [row for row in tree["misconception_socratic_branches"] if row["code"] == code]
    assert branch == tree["misconception_index"][code]
    text = branch["socratic_zh"]
    assert model in text and observation in text and unrelated not in text
    assert "？" in text and not re.search(r"(?:正确选项|答案是|应选[ABCD])", text)
    for step_id in tree["step_branch_index"]:
        assert _followup(kid, step_id, code) == _plain(text)


# Some stored codes predate the current distractors. Direct retrieval of those
# codes must stay on the subject of the original KC, including after updates.
@pytest.mark.parametrize(
    "kid,code,model,observation,unrelated",
    [
        ("h_phys.u01.t02.s1", "hp_particle_model_ref_err", "平均速率", "参考系", "车轮"),
        ("h_phys.u02.t01.s1", "hp_xt_vt_slope_area_mix", "重力", "质量", "时间"),
        ("h_phys.u03.t02.s1", "hp_diff_method_odd_drop", "补偿", "匀速", "奇数"),
        ("h_phys.u04.t01.s3", "hp_accel_dir_vel_dir_mix", "船头", "过河", "箭头"),
        ("h_phys.u05.t01.s4", "hp_derived_unit_decomp_err", "位置", "面积", "一焦耳"),
        ("h_phys.u06.t01.s1", "hp_derived_unit_decomp_err", "电荷量", "电子", "焦耳"),
        ("h_phys.u07.t01.s1", "hp_derived_unit_decomp_err", "数密度", "漂移速率", "焦耳"),
        ("h_phys.u08.t02.s1", "hp_kinetic_thm_frame_err", "动量", "冲量", "车内"),
        ("h_phys.u09.t01.s1", "hp_micrometer_half_mm_miss", "振子", "平衡位置", "螺距"),
        ("h_phys.u10.t01.s1", "hp_centripetal_extra_force", "导线", "安培力", "向心力"),
        ("h_phys.u11.t04.s1", "hp_brake_stop_overshoot", "原线圈", "磁通量", "车轮"),
        ("h_phys.u11.t04.s2", "hp_brake_stop_overshoot", "抽头", "匝数", "车轮"),
        ("h_phys.u12.t01.s4", "hp_exp_er_sys_bias_dir", "滴数", "厚度", "电流表"),
        ("h_phys.u12.t08.s1", "hp_brownian_thermal_motion_err", "自由膨胀", "内能", "悬浮微粒"),
        ("h_phys.u13.t01.s2", "hp_optics_medium_ray_geom_err", "光强", "逸出功", "球面"),
        ("h_phys.u13.t06.s3", "hp_brownian_thermal_motion_err", "半衰期", "母核", "悬浮微粒"),
    ],
)
def test_h_retained_misconception_queries_stay_with_the_current_model(
    kid, code, model, observation, unrelated
):
    tree = tutor.get_tutor_tree(kid)
    (branch,) = [row for row in tree["misconception_socratic_branches"] if row["code"] == code]
    assert branch == tree["misconception_index"][code]
    text = branch["socratic_zh"]
    assert model in text and observation in text and unrelated not in text
    assert "？" in text and not re.search(r"(?:正确选项|答案是|应选[ABCD])", text)
    for step_id in tree["step_branch_index"]:
        assert _followup(kid, step_id, code) == _plain(text)


def test_strobe_exposure_and_observed_mean_speeds():
    item = bank(J)["j_phys.u01.t04.s1"]["unseen_transfer"]
    stem = item["stem_zh"]
    times = [Decimal(t) for t in re.findall(r"\d+(?:\.\d+)?", stem)]
    assert len(times) == 4
    intervals = [v - u for u, v in zip(times, times[1:])]
    assert set(intervals) == {Decimal("0.05")}
    first, last = _values(item)
    assert "时间间隔完全相等" in first
    assert re.search("相邻等时段.*甲的平均速度逐段增大.*乙的平均速度相同", last)
    assert "不能证明" in item["steps"][-1]["why_zh"]


def test_sliding_mirror_uses_two_reference_frames():
    (spec,) = [b["spec"] for b in records(J, "boss") if b["boss_id"] == "j_phys.u04.boss04"]
    transfer = spec["unseen_transfer"]
    d, minimum = map(int, re.findall(r"(\d+)\s*cm", transfer["stem_zh"]))
    gap, correction = _values(transfer)
    assert "到玻璃板" in transfer["steps"][0]["prompt_zh"]
    assert "视差" in transfer["steps"][1]["prompt_zh"]
    # 以灯 A 为原点，朝板为正。镜像与物体在镜面两侧等距。
    for x in (minimum + 1, 2 * minimum, 27):
        before, after = x, x - d
        assert after > 0
        delta_gap = (after * 2 - after) - (before * 2 - before)
        delta_image = 2 * after - 2 * before
        assert delta_gap < 0 and delta_image == 2 * delta_gap
        assert f"减小 {-delta_gap} cm" in gap
        assert f"向 A 移 {-delta_image} cm" in correction
        assert str(-delta_image) not in gap


def test_inverse_moment_arm_and_off_centre_pivot():
    cases = [row for row, _ in _bank_cases(J, "u08.t05.s3")]
    (row,) = [r for r in cases if "右上方" in r["stem_zh_template"]]
    answer = _plain(_final(row))
    assert "垂直于OC" in answer and "P点" in answer and "左上" in answer and "逆时针" in answer
    # C=(a,b), P=(p,0). OC·CP=0. At P the vertical component controls the torque.
    for a, b in [(3, 4), (2, 1), (5, 12)]:
        p = Fraction(a * a + b * b, a)
        dx, dy = a - p, b
        assert dx < 0 and dy > 0 and a * dx + b * dy == 0 and p * dy > 0
    items = [r for r, _ in _bank_cases(J, "u08.t06.s1")]
    (lever,) = [r for r in items if "中点偏左" in r["stem_zh_template"]]
    v = _plain(_final(lever))
    assert "支点O到最右端的距离" in v and "向下" in v and "顺时针" in v
    assert "半杆长" not in v
    # 左臂 2、右臂 4 时，左端 6 N 对应右端最小力 3 N。
    assert 6 * 2 == 3 * 4 and 6 * 2 != 3 * (2 + 4) / 2
    for r in items:
        first, last = r["steps"]
        early = first["hints"][1]
        assert "沿" in early["prompt_zh"] and "作用线" in early["prompt_zh"]
        assert early["prompt_zh"] != last["hints"][1]["prompt_zh"]
        assert "长过" not in early["prompt_zh"]


def test_lever_perturbations_change_a_product_not_a_sum():
    cases = [r for r, _ in _bank_cases(J, "u08.t07.s4")]
    assert len(cases) == 4
    for row, (n, d) in zip(cases, [(1, 0), (-1, 0), (0, 1), (0, -1)], strict=True):
        a, x, b, y = 2 + n, 3 + d, 3 + n, 2 + d
        result = _final(row)
        assert a * x - b * y == n - d
        assert ("左端下沉" if a * x > b * y else "右端下沉") in result
        assert "下沉" not in _values(row)[0]
        if n + d == 1:
            # 错项可以选错物理运算，但不能连加法也算错。
            sums = re.findall(
                r"(\d+)\+(\d+)=(\d+)",
                " ".join(_plain(v) for v in row["steps"][1]["options"].values()),
            )
            assert len(sums) == 2
            assert all(int(u) + int(v) == int(w) == a + x == b + y for u, v, w in sums)


def test_two_range_limits_and_their_intersection():
    transfer = bank(J)["j_phys.u10.t12.s3"]["unseen_transfer"]
    first, last = transfer["steps"]
    assert "3V" in _plain(first["prompt_zh"]) and "0.6A" in _plain(last["prompt_zh"])
    assert "6V" in _plain(transfer["stem_zh"]) and "5Ω" in _plain(transfer["stem_zh"])

    def inside(r):
        current = 6 / (5 + r)
        return current * r <= 3, current <= Fraction(3, 5)

    step = Fraction(1, 10000)
    assert inside(5 - step) == (True, False)
    assert inside(Fraction(5)) == (True, True)
    assert inside(5 + step) == (False, True)
    for answer in _values(transfer):
        assert _plain(answer).startswith("5Ω")
    assert "同时满足" in _final(transfer)


def test_motor_heat_and_parallel_measurements_are_not_interchangeable():
    cases = [r for r, _ in _bank_cases(J, "u11.t09.s1")]
    motor, battery = cases[:2]
    first, last = _values(motor)
    assert "做功" in first and "发热" in first and "UIt" not in first
    assert "UIt-I^2Rt" in _plain(last)
    assert "化学能" in _values(battery)[0] and "W-Q" in _plain(_final(battery))
    transfer = bank(J)["j_phys.u11.t09.s1"]["unseen_transfer"]
    assert "2.5W" in _plain(_final(transfer)) and "0.5W" in _plain(_final(transfer))
    assert 6 * Fraction(1, 2) - 2 * Fraction(1, 2) ** 2 == Fraction(5, 2)
    experiment = bank(J)["j_phys.u11.t05.s4"]["unseen_transfer"]
    parallel_voltage = Fraction(5, 2)
    lamp_current = Fraction(8, 10) - parallel_voltage / 5
    assert lamp_current * parallel_voltage == Fraction(3, 4)
    assert "0.75W" in _plain(_final(experiment))
    assert "保持" in experiment["steps"][1]["prompt_zh"]


def test_radio_and_fibre_can_arrive_together_at_different_speeds():
    transfer = bank(J)["j_phys.u12.t06.s1"]["unseen_transfer"]
    speed, arrival = transfer["steps"]
    fast, slow = map(int, re.findall(r"(\d+) m", arrival["prompt_zh"]))
    c = 300_000_000
    assert fast > slow and Fraction(fast, c) == Fraction(3 * slow, 2 * c) == Fraction(3, 10**6)
    assert "同时" not in _response(speed)
    correct = _display(_response(arrival))
    assert "无线电波>光纤玻璃中激光>空气中测距声脉冲" in correct
    assert "同时到" in correct
    (premature,) = [answer for answer in arrival["options"].values() if "一定先到" in answer]
    assert not _grade(arrival, J, premature).is_correct


def test_meter_and_power_distractors_differ_across_both_grading_entries():
    for key in ("j_phys.u11.t01.s2", "j_phys.u11.t06.s4"):
        transfer = bank(J)[key]["unseen_transfer"]
        step = transfer["steps"][0]
        for letter, value in step["options"].items():
            good = letter == step["expected_answer"]
            assert _grade(step, J, value).is_correct == good
            direct = physics.verify_physics_answer(
                _response(step),
                value,
                subject_id=J,
                checker=_binding(key)["checker"],
                answer_type="choice",
                question=transfer["stem_zh"],
            )
            assert direct.passed == good, (key, value, direct)
    meter = bank(J)["j_phys.u11.t01.s2"]["unseen_transfer"]
    for response in ["1225 kWh，9787 - 8562", "12.25 kWh"]:
        assert not _grade(meter["steps"][0], J, response).is_correct


def _check_closed_physics_case(row, n, original_wrong):
    """字母、完整正文和旧错例分别走实用判分。另验所给选项经过底层函数的结果。"""
    step = row["steps"][n]
    correct = _response(step)
    checker = step.get("checker") or _binding(step["kc_id"])["checker"]
    for letter, body in step["options"].items():
        expected = letter == step["expected_answer"]
        for reply in [letter, body]:
            outcome = _grade(step, H, reply)
            assert outcome.is_correct == expected and outcome.chosen_key == letter
            assert outcome.misconception_code == step["distractor_misconceptions"].get(letter, "")
        verdict = physics.verify_physics_answer(
            correct,
            body,
            subject_id=H,
            checker=checker,
            answer_type="choice",
            question=row["stem_zh_template"],
        )
        assert verdict.passed == expected, (correct, body, verdict)
    for reply in original_wrong:
        assert not _grade(step, H, reply).is_correct, (correct, reply)


def test_charge_transfer_and_conductor_centre_encode_opposite_fields():
    cases = list(_boss_cases(H, "u06.boss01"))
    (row,) = [
        z
        for z in cases
        if "转移出 3 个电子" in z["stem_zh_template"] and "3.6×10⁻¹⁷" in z["stem_zh_template"]
    ]
    stem = row["stem_zh_template"]
    assert "向右" in stem and "球心" in stem
    electron = Fraction("1.6e-19")
    q = 3 * electron
    E = Fraction("3.6e-17") / q
    assert E == 75 and 3 * E == 225
    charge, field, induced = _values(row)
    assert charge == "+3e" and field == "75 N/C，向右" and induced == "75 N/C，向左"
    _check_closed_physics_case(row, 1, ["7.5 N/C，向右", "75 N/C，向左", "75 C/N，向右"])


def test_slider_sensor_millivolts_milliamperes_and_overload():
    predicted = []
    for row in _boss_cases(H, "u07.boss02"):
        zero, dx, dv, tick, n, span, main, j, coil, limit, series = _given_numbers(row)
        assert (tick, n, span) == (1, 50, 49) and 0 <= j < n
        correction = j * (tick - span / n)
        extension = (main + correction - zero) / 10
        mV = extension * dv * 1000 / dx
        mA = mV / (coil + series)
        assert mA * coil + mA * series == mV
        first, second, final = _values(row)
        assert _magnitude(first, "mm") == correction and _magnitude(second, "cm") == extension
        decision, voltage, current = final.split("，")
        assert _magnitude(voltage, "mV") == mV and _magnitude(current, "mA") == mA
        assert decision == ("会" if mA > limit else "不会")
        predicted.append((mA, mA > limit))
        assert "不得实际接入" in row["steps"][-1]["prompt_zh"]
        _check_closed_physics_case(
            row, 2, [f"会，{float(10 * mA):g} mA", f"会，{int(mV)} mV，{float(10 * mA):g} mA"]
        )
    assert len(predicted) == 8 and sum(b for _, b in predicted) == 2
    assert max(i for i, b in predicted if not b) == Fraction(964, 1000)
    assert min(i for i, b in predicted if b) == Fraction(1176, 1000)


def test_radius_from_chord_uses_half_angle_and_centimetres():
    checked = set()
    for stem, row, last in _contexts("u10.t03.s4"):
        length, angle = map(float, re.findall(r"(\d+)(?: mm|°)", stem))
        centre_angle = angle if "圆心角" in stem else angle * 2
        radius = length / 10 / (2 * math.sin(math.radians(centre_angle / 2)))
        value = float(_magnitude(_response(last), "cm"))
        assert value == float(f"{radius:.3g}")
        assert "三位有效数字" in last["prompt_zh"]
        assert "不平行" in row["steps"][0]["prompt_zh"]
        if centre_angle == 180:
            assert "直径" in last["why_zh"] and value * 2 == length / 10
        _check_closed_physics_case(row, 1, [f"约{10 * value:g} cm", f"{10 * value:g} cm"])
        checked.add(centre_angle)
    assert checked == {60, 90, 120, 180}


def test_no_slip_requires_a_common_nonnegative_tension():
    count = 0
    for row, params in _bank_cases(H, "u04.t07.s4"):
        condition = params["sc"]
        masses = [Fraction(x) for x in re.findall(r"([\d.]+)\s*kg", condition)]
        near, far = masses[0], masses[-1]
        side = 1 if "异侧" in condition else -1

        def feasible(w, near=near, far=far, side=side):
            # w 表示角速度的平方。同一绳力须同时满足两块的静摩擦界限。
            lower = max(0, near * (side * w - 3), far * (2 * w - 3))
            upper = min(near * (side * w + 3), far * (2 * w + 3))
            return lower <= upper

        assert "有无有限上限" in row["stem_zh_template"]
        demand = abs(2 * far - side * near)
        if demand:
            limit = 3 * (near + far) / demand
            assert Fraction(_final(row)) == limit
            assert feasible(limit) and feasible(limit - Fraction(1, 1000))
            assert not feasible(limit + Fraction(1, 1000))
        else:
            assert _final(row) == "没有有限上限" and side == 1
            assert all(feasible(w) for w in [0, 1, 100, 10**9])
            count += 1
    assert count == 1


def test_launch_speed_vs_circular_and_escape_speeds():
    states = set()
    for stem, answer, _, _ in _trap_rows("u04.t11.s1"):
        r = float(re.search(r"半径\s*(\d+) km", stem)[1]) * 1000
        g = float(re.search(r"加速度\s*([\d.]+) m/s", stem)[1])
        vc2 = g * r
        if "恰为" in stem:
            v2 = vc2
        else:
            v2 = (1000 * float(re.search(r"速率([\d.]+) km/s", stem)[1])) ** 2
        # 过近地点还是远地点由径向曲率决定。比机械能非负才可逃逸。
        state = (
            "切入地面"
            if v2 < vc2
            else "近地圆轨道"
            if v2 == vc2
            else "有界椭圆"
            if v2 / 2 < vc2
            else "不再受地球束缚"
        )
        assert state in answer
        if v2 < vc2:
            assert "不切入" not in answer
        states.add(state)
    assert len(states) == 4


def test_contact_reaction_changes_sign_on_vertical_inner_track():
    outcomes = []
    for stem, answer, _, _ in _trap_rows("u05.t04.s4"):
        assert "单侧" in stem and "1 kg" in stem and "半径1 m" in stem
        v = float(re.search(r"速率(?:平方)?(\d+)", stem)[1])
        radial = v if "速率平方" in stem else v**2
        reaction = radial + (10 if "最低点" in stem else -10)
        if reaction < 0:
            assert "无法保持" in answer
        else:
            assert answer == f"{reaction:g}N"
        outcomes.append(reaction)
    assert set(outcomes) == {14, 6, 0, -6}


def test_bob_restoring_force_and_wave_polarizer_limits():
    _, row, _ = next(z for z in _contexts("u09.t03.s4") if "等于重力" in z[0])
    assert "没有重力摆式回复" in _final(row)
    assert "不能把零代入" in row["steps"][1]["why_zh"]
    assert "车" in row["steps"][0]["prompt_zh"] and "电场" in row["steps"][1]["prompt_zh"]
    outcomes = []
    for r in _transfers("u09.t11.s3"):
        stem = r["stem_zh"]
        intensity, *angles = map(int, re.findall(r"(\d+)(?:个单位|°)", stem))
        if "完全消光" in stem:
            assert len(angles) == 1
            angles[0] += 90
        for angle in angles:
            intensity *= math.cos(math.radians(angle)) ** 2
        assert math.isclose(float(_final(r)), intensity, rel_tol=1e-10)
        outcomes.append(round(intensity, 8))
    assert outcomes == [8, 4, 1]


def test_prism_edge_with_air_water_and_index_matching():
    results = []
    for stem, answer, _, _ in _trap_rows("u09.t08.s3"):
        assert "正入射" in stem and "45°" in stem and "1.50" in stem
        n = (
            1
            if "外为空气" in stem
            else 1.5
            if "同种玻璃" in stem
            else float(re.search(r"为折射率([\d.]+)", stem)[1])
        )
        k = 1.5 * math.sin(math.pi / 4)
        expected = (
            "超过临界角"
            if k > n
            else "未到临界"
            if n < 1.5
            else "等折射率"
            if n == 1.5
            else "光疏到光密"
        )
        assert expected in answer
        if n < 1.5:
            c = math.degrees(math.asin(n / 1.5))
            assert (c < 45) == (n == 1)
        results.append(n)
    assert sorted(results) == [1, 1.33, 1.5, 1.6]


def test_accelerating_cylinder_uses_pressure_at_the_piston():
    values = []
    for row in _transfers("u12.t03.s2"):
        stem = row["stem_zh"]
        force, mass, area, *extra = map(Fraction, re.findall(r"(\d+)\s*(?:N|kg|cm²|m/s²)", stem))
        assert "沿轴只受" in stem and "平均压强" in row["steps"][1]["prompt_zh"]
        a = 0 if "匀速" in stem else extra[0] * (-1 if "加速度向左" in stem else 1)
        p = _magnitude(_final(row), "kPa")
        assert p * 1000 * area / 10000 - force == mass * a
        values.append(p)
    assert values == [101, 99, 100]


def test_hose_volume_and_fitted_pressure_axis_intercept():
    for row in _transfers("u12.t03.s4"):
        stem = row["stem_zh"]
        assert "容积恒为" in stem and "等温" in stem
        before, p0, extra, after = map(Fraction, re.findall(r"(\d+) (?:mL|kPa)", stem))
        p = _magnitude(_final(row), "kPa")
        # 从 (1/p, 读数) 直线上两点重建隐藏容积。
        slope = (before - after) / (1 / p0 - 1 / p)
        assert after - slope / p == -extra and p > p0
        assert "少一个常量" in _values(row)[0] and "为负" in row["steps"][0]["why_zh"]


def test_transformer_opens_removes_or_adds_a_secondary_branch():
    currents = []
    for row in _transfers("u11.t05.s1"):
        stem = row["stem_zh"]
        u1, u2, r = map(Fraction, re.findall(r"(\d+) (?:V|Ω)", stem))
        assert "保持为" in stem and "忽略励磁" in stem and "两只" in stem
        n = (
            0
            if "全部断开" in stem
            else 1
            if "拆去一支" in stem
            else 3
            if "第三只" in stem
            else None
        )
        i1 = _magnitude(_final(row), "A")
        assert i1 * u1 == n * u2 * u2 / r
        assert "对照" in row["steps"][0]["prompt_zh"] and "题干" in row["steps"][1]["prompt_zh"]
        currents.append(10 * i1)
    assert currents == [1, 3, 0]


def test_radiant_power_and_emission_threshold_are_separate():
    for row in _transfers("u13.t01.s1"):
        first, last = map(int, re.findall(r"(\d+) K", row["stem_zh"]))
        assert "表面积不变" in row["stem_zh"]
        assert Fraction(_final(row).removesuffix("倍")) == Fraction(last, first) ** 4
    stem, ans, step, _ = next(r for r in _trap_rows("u13.t05.s4") if "第三级跃迁到第二级" in r[0])
    w = Fraction(re.search(r"逸出功为([\d.]+) eV", stem)[1])
    photon = Fraction("13.6") * (Fraction(1, 4) - Fraction(1, 9))
    assert ans.endswith(f"{float(photon - w):.2f}eV") and "漏计" in ans
    (decoy,) = [v for v in step["options"].values() if "1.89 eV" in v]
    assert not _grade(step, H, decoy).is_correct


def test_vacuum_displacement_samples_do_not_identify_the_only_force():
    observations = list(_trap_rows("u01.t08.s1"))
    assert len(observations) == 5
    for s, answer, step, _ in observations:
        hint = step["hints"][1]
        assert "光滑斜槽" in hint["prompt_zh"] and hint["sub_expected"] == "未必消失"
        if "比值恒定" in s:
            # 真空斜面支持力不为零。静止释放的滑块沿面路程仍正比于时间平方。
            sin_theta = Fraction(3, 5)
            x = [Fraction(1, 2) * 10 * sin_theta * t**2 for t in [1, 2, 3]]
            assert x == [3, 12, 27] and sin_theta < 1 and "不能单凭" in answer
        elif "一对高度" in s:
            assert "仍需更多观测" in answer
        elif "三个相等" in s:
            assert [t**2 - (t - 1) ** 2 for t in [1, 2, 3]] == [1, 3, 5]
            assert "不符合" in answer
        elif "纸片" in s:
            assert "阻力差异" in answer
        else:
            assert "分辨率以内" in s and "无明显关联" in answer


def test_nonzero_tension_can_differ_from_the_weight_even_with_a_light_cord():
    (row,) = [r for r, _ in _bank_cases(H, "u03.t02.s4") if "大于m" in r["stem_zh_template"]]
    assert "阻力已补偿" in row["stem_zh_template"]
    correct = r"张力占悬挂端重力的比例为 $\frac{M}{M+m}$"
    assert _final(row) == correct
    options = set(row["steps"][-1]["options"].values())
    complement = r"张力占悬挂端重力的比例为 $1-\frac{M}{M+m}$"
    assert complement in options
    assert not _grade(row["steps"][-1], H, complement).is_correct
    for M, m in [(4, 3), (10, 1), (999, 1)]:
        acceleration = Fraction(m * 10, M + m)
        tension = m * (10 - acceleration)
        ratio = tension / (m * 10)
        assert tension == M * acceleration and ratio == Fraction(M, M + m)
        assert 1 - ratio < ratio < 1 < 1 / ratio


def test_square_field_graphs_distinguish_signed_areas():
    cases = [r for i, r, _ in _cases(_senior_specs("u06.t10.s1")[2]) if i >= 0]
    # 起速 1，先加速再减速。加速度图有向面积为零，位移仍为正。
    v = [1, 3, 1]
    assert v[2] - v[0] == 0 and sum(a + b for a, b in zip(v[:-1], v[1:], strict=True)) / 2 == 4
    # 速度从 +2 匀变到 -2，有向面积为零，速度变化不为零。
    initial, final = 2, -2
    assert (initial + final) / 2 == 0 and final - initial == -4
    assert [_final(r) for r in cases] == [
        "初末速度相同",
        "初末位置重合",
        "必有方向反转",
        "始终向右",
        "初末速度相同",
    ]
    for row in cases:
        first = row["steps"][0]
        hint = first["hints"][1]
        assert "方波" in first["prompt_zh"] and "等大反向" in _response(first)
        assert "大小加倍" in hint["prompt_zh"] and hint["sub_expected"] == "加倍"


def test_meter_bias_from_two_synthetic_load_settings():
    rows = [r for r, _ in _bank_cases(H, "u07.t10.s2")]
    # Each pair is (ammeter current, voltmeter reading).
    E, r = 6, 2
    for row in rows:
        stem = row["stem_zh_template"]
        first = row["steps"][0]
        assert "电压表直接跨电源" in first["prompt_zh"] and "读数加上" in _response(first)
        branch = any(x in stem for x in ["负载支路", "只测另一支路", "只测负载。"])
        Ra = 0 if "理想电流表" in stem else 1
        Rv = 9 * r if "九倍" in stem else 12
        conductance = 0 if "电压表理想" in stem else Fraction(1, Rv)
        readings = []
        for load in [3, 9]:
            if branch:
                equivalent = 1 / (conductance + Fraction(1, load + Ra))
                u = E * equivalent / (equivalent + r)
                i = u / (load + Ra)
                assert i + u * conductance == (E - u) / r
            else:
                assert "总电流" in stem and "只测负载" in stem
                equivalent = 1 / (conductance + Fraction(1, load))
                i = E / (r + Ra + equivalent)
                u = i * equivalent
            readings.append((i, u))
        (i1, u1), (i2, u2) = readings
        fitted_r = (u1 - u2) / (i2 - i1)
        fitted_e = u1 + i1 * fitted_r
        if not conductance or Ra == 0:
            assert fitted_e == E and fitted_r == r and _final(row) == "两者均无偏"
        elif branch:
            if Rv == 9 * r:
                assert fitted_r / r == fitted_e / E == Fraction(9, 10)
            assert fitted_e < E and fitted_r < r and _final(row) == "两者都偏小"
        else:
            assert fitted_e == E and fitted_r == r + Ra and _final(row) == "电动势无偏，内阻偏大"
    assert len(rows) == 5
    answers = [ans for _, ans, _, _ in _trap_rows("u07.t10.s2")]
    assert "重复测量去除系统偏差" in answers[2] and answers[-1] == "结论成立"


def test_relative_and_ground_velocities_are_distinct_in_ejection():
    speeds = []
    for row in _transfers("u08.t08.s3"):
        stem = row["stem_zh"]
        initial, car, load, speed = map(Fraction, re.findall(r"(\d+) (?:m/s|kg)", stem))
        v = -speed if "配重对地向左" in stem else speed
        final = _magnitude(_final(row), "m/s")
        assert (car + load) * initial == car * final + load * v
        assert initial - load * (v - final) / (car + load) == final
        assert "若给的是" in row["steps"][0]["prompt_zh"] and "相对" in _values(row)[0]
        assert "对地速度" in row["steps"][1]["prompt_zh"]
        speeds.append(final)
    assert speeds == [2, 4, 5]


def test_drift_velocity_cancels_both_forces_for_either_charge_sign():
    for spec in _senior_specs("u10.t06.s3"):
        step = spec["steps"][0]
        prompt = step["prompt_zh"]
        hint = step["hints"][1]
        assert "向下" in prompt and "向里" in prompt and "向右" in prompt
        assert "正电荷" in hint["prompt_zh"] and "向里" in hint["prompt_zh"]
        assert "两种力同时反向" in step["why_zh"]
        for q in [1, -1]:
            ey, bz = -6, -2
            vx = Fraction(ey, bz)
            magnetic = -q * vx * bz
            assert magnetic + q * ey == 0 and vx > 0
            assert ("向上" if magnetic > 0 else "向下") == (
                hint["sub_expected"] if q > 0 else "向下"
            )
            assert q * (ey - 2 * vx * bz) != 0
        assert "抵消电场力" in _response(step)


def test_plane_wave_review_uses_its_own_experiment_for_each_second_hint():
    prompts = set()
    cases = _cases(_senior_specs("u11.t07.s3")[2])
    for i, row, _ in cases:
        if i < 0:
            continue
        stem = row["stem_zh_template"]
        first, second = row["steps"]
        q = second["hints"][1]["prompt_zh"]
        assert "稳定的直流" in first["prompt_zh"] and "变化电场" in _response(first)
        assert "{" not in q and q not in prompts
        prompts.add(q)
        right = _final(row)
        if "无线通信" in stem:
            assert "机械波" in right and "声音" in q and "传播不要求" in second["why_zh"]
        elif "紫外线" in stem:
            assert "频率高" in right and "波峰" in q and "速率相同" not in q
        elif "水平向右" in stem:
            assert "垂直" in right and "绳波" in q
        elif "调幅" in stem:
            assert "这是解调" in right and "选台" in q
        else:
            assert "折射率" in stem and "距离变短" in right and "周期" in q
    assert len(prompts) == 5


def test_stopping_voltage_threshold_and_counting_rate():
    endpoints = set()
    emitted = dark = 0
    for row in _boss_cases(H, "u13.boss02"):
        stem = row["stem_zh_template"]
        f1, f2, f = map(Fraction, re.findall(r"([\d.]+) × 10¹⁴ Hz", stem))
        v1, v2 = map(Fraction, re.findall(r"([\d.]+) V", stem))
        slope = (v2 - v1) / (f2 - f1)
        cutoff = f1 - v1 / slope
        assert slope == Fraction(414, 1000) and slope * (f2 - cutoff) == v2
        first, second, third = _values(row)
        assert Fraction(first.removesuffix(" × 10¹⁴ Hz")) == cutoff
        energy = slope * (f - cutoff)
        if energy > 0:
            assert "能发射" in second and Fraction(re.search(r"([\d.]+) eV", second)[1]) == energy
            assert "期望加倍" in third and "能量上限不变" in third
            emitted += 1
        else:
            assert energy < 0 and second.startswith("不能发射") and "两次均无计数" in third
            dark += 1
        endpoints.add(f - cutoff)
    assert emitted == 6 and dark == 2
    assert {Fraction(1, 100), Fraction(-1, 100)} <= endpoints


def test_open_vessel_excess_heat_goes_to_vaporization():
    excess = Counter()
    for row, _ in _bank_cases(J, "u09.t04.s2"):
        stem = row["stem_zh_template"]
        assert "忽略过热" in stem and "末态仍有液态水" in stem and "标准大气压" in stem
        assert "高估" in stem and r"4.2\times 10^3" in stem
        mass, t0, energy = map(Fraction, re.findall(r"(?:\bm|t_0|Q) = ([\d.]+)", stem))
        cap = mass * 4200
        warm = cap * (100 - t0)
        latent = energy * 1000 - warm
        assert 0 < latent < 2260000 * mass
        first, last = row["steps"]
        delta = Fraction(_response(first))
        assert delta * cap == energy * 1000
        amount = latent / cap
        assert delta - amount + t0 == 100 and amount == _magnitude(_final(row), "°C")
        assert "实际末温为 100 ℃" in last["action_zh"]
        assert first["quantity_kind"] == last["quantity_kind"] == "temp_diff"
        excess[amount] += 1
        for value in [str(amount), f"{amount} ℃", f"{amount} K"]:
            assert _grade(last, J, value).is_correct
        for value in [
            "100",
            str(delta),
            f"{float(amount) + 273.15} K",
            f"{amount} J",
            str(-amount),
        ]:
            assert not _grade(last, J, value).is_correct
        assert _grade(last, J, "0").misconception_code == "domain_boundary_omitted"
    assert excess == Counter({10: 4, 20: 4, 30: 4, 40: 2})


def test_observation_window_changes_the_comparison():
    cases = list(_bank_cases(J, "u01.t03.s1"))
    row = cases[0][0]
    t, a, b = _given_numbers(row)
    diff = (b - a) / t
    assert "同一起跑线同时起跑" in row["stem_zh_template"]
    assert f"乙多跑 {b - a} m" in _final(row) and f"比甲大 {diff} m/s" in _final(row)
    row = cases[1][0]
    u, v = _given_numbers(row)
    ratio = (100 / u) / (100 / v)
    assert f"甲的平均速度是乙的 {float(ratio)} 倍" in _final(row)
    horizontal = [
        r
        for r, _ in _bank_cases(J, "u01.t06.s4")
        if re.search("水平线|平行于时间轴", r["stem_zh_template"])
    ]
    stopped, moving = horizontal
    assert "累计路程" in stopped["stem_zh_template"] and "速度恒为零" in _final(stopped)
    a, b, v = _given_numbers(moving)
    assert "矩形面积" in _final(moving) and f"{v * (b - a)} m" in _final(moving)


def test_sliding_block_second_force_is_not_the_net_force():
    (row,) = [r for r, _ in _bank_cases(J, "u06.t10.s1") if "第二段加速" in r["stem_zh_template"]]
    p1, p2 = _given_numbers(row)
    assert "接触面和压力相同" in row["stem_zh_template"] and "第一段匀速" in row["stem_zh_template"]
    friction = p1
    assert p2 > friction
    assert f"摩擦力仍为 {friction} N" in _final(row)
    assert f"合力为 {p2 - friction} N，方向向右" in _final(row)
    assert row["steps"][1]["hints"][1]["sub_expected"] not in _final(row)
    for case in _boss_cases(J, "u06.boss04"):
        first, second, _ = _values(case)
        m, dm, g = _given_numbers(case)
        assert "竖直向下" in first and "只有在水平段才与支持力方向相反" in first
        assert _magnitude(second, "N") == g * (m + dm) / 1000


def test_resealed_hydrometer_and_overpressure_use_opposite_height_conventions():
    (row,) = [r for r, _ in _bank_cases(J, "u07.t13.s3") if "重新密封" in r["stem_zh_template"]]
    for fluid, old_mass, A in [(1, 10, 2), (Fraction(6, 5), 50, 4)]:
        new_mass = old_mass + 1
        submerged = Fraction(new_mass, 1) / (fluid * A)
        indicated = old_mass / (A * submerged)
        assert indicated < fluid and "密度读小" in _final(row)
    (row,) = [r for r, _ in _bank_cases(J, "u07.t05.s1") if "密闭探头" in r["stem_zh_template"]]
    assert "探头内气压高于外界" in row["stem_zh_template"]
    # Liquid pressure at the bottom is independent of which arm is used.
    for p in (101000, 105000):
        other = 100000
        h_open = Fraction(8, 10)
        h_closed = h_open - Fraction(p - other, 10000)
        assert p + 10000 * h_closed == other + 10000 * h_open
        assert 0 < h_closed < h_open and "这一侧液面较低" in _final(row)


def test_equal_volume_oil_and_water_do_not_have_equal_mass():
    (row,) = [r for r, _ in _bank_cases(J, "u09.t03.s1") if "0.90" in r["stem_zh_template"]]
    v, r1, r2 = map(Fraction, re.findall(r"([\d.]+)\\text\{ (?:mL|g/cm)", row["stem_zh_template"]))
    first, second = _values(row)
    assert f"水为 {v * r1} g" in first and f"油为 {v * r2} g" in first
    assert f"移去 {v * (r1 - r2)} g 水" in second and "比较温升" in second


def test_nuclear_source_and_thermal_collector_are_different_systems():
    (row,) = [r for r, _ in _bank_cases(J, "u12.t07.s2") if "集热器" in r["stem_zh_template"]]
    assert "太阳内部的轻原子核" in row["stem_zh_template"] and "散热" in row["stem_zh_template"]
    step = row["steps"][-1]
    correct = _response(step)
    assert "核聚变" in correct and "水吸收" in correct and "内能增加" in correct
    for phrase in ["重核裂变", "水箱中的水也靠", "全部能量"]:
        (wrong,) = [v for v in step["options"].values() if phrase in v]
        assert not _grade(step, J, wrong).is_correct
    assert sum("聚变" in x for x in step["options"].values()) == 3


def test_vernier_alignment_implies_displayed_zero_position():
    seen = set()
    for stem, row, last in _contexts("u07.t02.s1"):
        assert "闭合时两尺零线对齐" in stem and "主尺每格 1 mm" in stem
        n, length = map(int, re.search(r"游标(\d+)格[跨共](\d+) mm", stem).groups())
        left, right, k, tick = map(
            int,
            re.search(
                r"主尺 (\d+) mm 与 (\d+) mm 之间，游标第 (\d+) 条刻线与主尺 (\d+) mm", stem
            ).groups(),
        )
        x = _magnitude(_final(row), "mm")
        assert tick - x == k * Fraction(length, n)
        assert left < x < right and x - left == Fraction(k, n)
        assert 0 < k < n and n == length + 1
        # A one-mark error and using the long vernier pitch must not give the same reading.
        assert {x - Fraction(1, n), x + Fraction(1, n), left + k * Fraction(length, n)}.isdisjoint(
            {x}
        )
        for delta in (-1, 1):
            assert any(
                _magnitude(v, "mm") == x + Fraction(delta, n) for v in last["options"].values()
            )
        seen.add(n)
    assert seen == {10, 20, 25, 40, 50}


def test_elevator_normal_force_is_not_net_force_or_speed():
    ratios = set()
    for stem, answer, step, raw in _trap_rows("u03.t06.s1"):
        assert "竖直向上为正" in step["prompt_zh"] and "仅受重力" in stem
        if "一半" in stem:
            ratio = Fraction(1, 2)
        elif "相同" in stem:
            ratio = 1
        elif "读数为零" in stem:
            ratio = 0
        else:
            ratio = Fraction(re.search(r"物重的([\d.]+)倍", stem)[1])

        def accel(value):
            value = _plain(value)
            if value == "0":
                return 0
            assert value.endswith("g")
            f = value[:-1]
            return -1 if f == "-" else 1 if f == "+" else Fraction(f)

        good = [v for v in step["options"].values() if 1 + accel(v) == ratio]
        assert good == [_response(step)]
        if "向上运动" in stem:
            assert accel(answer) < 0
        if "下行" in stem:
            assert accel(answer) == 0
        ratios.add(ratio)
    assert ratios == {0, Fraction(1, 2), Fraction(9, 10), 1, Fraction(6, 5)}


def test_reciprocal_pairs_need_both_recipients():
    matched = Counter()
    for row, _ in _bank_cases(H, "u02.t05.s2"):
        stem = row["stem_zh_template"]
        actual = _final(row)
        if "僵持" in stem:
            assert "既非相互作用力也非一对平衡力" in actual
            matched["neither"] += 1
        elif "茶杯" in stem:
            assert actual.startswith("一对平衡力") and "都是茶杯" in actual
            matched["balance"] += 1
        else:
            names = "绳和甲队" if "甲队" in stem else "鸡蛋和石头" if "鸡蛋" in stem else "墙和人"
            assert actual.startswith("相互作用力") and names in actual
            matched["reciprocal"] += 1
    assert matched == {"neither": 1, "balance": 1, "reciprocal": 3}


def test_base_units_also_match_the_table_and_the_derived_quantity():
    expressions = {"速率": "m/s", "加速度": "m/s²", "力": "kg·m/s²"}
    base = {"质量": "kg", "长度": "m", "时间": "s"}
    seen = set()
    for spec in _senior_specs("u03.t04.s1"):
        first = spec["steps"][0]
        fields = re.findall("速率|加速度|质量|长度|时间|力", first["prompt_zh"])
        assert len(fields) == 4 and set(fields[:3]) == base.keys()
        units = [base[v] for v in fields[:3]] + [expressions[fields[3]]]
        assert _response(first).split("、") == units
        assert all(s not in _response(first) for s in ("N", "min", "cm"))
        seen.add(fields[3])
    assert seen == expressions.keys()


def test_pulley_checks_both_single_body_and_combined_changes():
    results = set()
    for stem, row, last in _contexts("u05.t05.s3"):
        m1, m2, h, g = map(Fraction, re.findall(r"(\d+) (?:kg|m\b)", stem))
        a = g * (m1 - m2) / (m1 + m2)
        tension = m1 * (g - a)
        assert a > 0 and tension == m2 * (g + a)
        kinetic = (m1 + m2) * a * h
        assert kinetic == (m1 - m2) * g * h
        if "求甲" in stem:
            work = -tension * h
        elif "求乙" in stem:
            work = tension * h
        else:
            work = kinetic if "求两物体动能" in stem else 0
        assert _magnitude(_final(row), "J") == work
        results.add(work)
    assert results == {-24, 24, 0, 10}


def test_two_forms_of_potential_energy_must_both_be_known():
    for stem, answer, step, raw in _trap_rows("u05.t05.s2"):
        initial, *changes = map(int, re.findall(r"(\d+) J", stem))
        if "未记录" in stem:
            assert answer == "无法唯一确定"
            assert {initial + changes[0] - u for u in (0, 6)} == {15, 21}
        else:
            if "均未改变" in stem:
                assert not changes
                changes = [0, 0]
            drop, gain = changes
            assert _magnitude(answer, "J") + gain == initial + drop


def test_negative_probe_resolves_force_and_horizontal_component():
    values = []
    for row, _ in _bank_cases(H, "u06.t06.s1"):
        stem = row["stem_zh_template"].replace("−", "-")
        q = int(re.search(r"电荷量为 ([-\d]+) μC", stem)[1])
        assert q < 0 and "正向向右" in stem
        if "切线水平" in stem:
            slope = 0
        elif "横坐标每增加" in stem:
            run, rise = map(
                int, re.search(r"横坐标每增加 (\d+) m，纵坐标增大 (\d+) V", stem).groups()
            )
            slope = Fraction(rise, run)
        else:
            slope = int(re.search(r"切线斜率为 ([-+\d]+) V/m", stem)[1])
        force, field = -q * slope, -slope
        x, f = _final(row).split("，")
        assert _magnitude(x, "V/m") == field and _magnitude(f, "μN") == force
        assert field * force < 0 or force == field == 0
        values.append(field)
    assert set(values) == {-4, -3, 0, 1, 2}


def test_split_supply_capacitor_charge_and_electrometer_readout():
    checked = 0
    for stem, row, last in _contexts("u06.t07.s2"):
        c, u = map(int, re.search(r"电容为 (\d+) nF.*接 (\d+) V", stem).groups())
        connected = "保持接通" in stem
        if "板距加倍" in stem:
            f = Fraction(1, 2)
        elif "相对介电常数" in stem:
            f = int(re.search(r"相对介电常数为 (\d+)", stem)[1])
        elif "板距减到原来的三分之一" in stem:
            f = 3
        else:
            assert "正对面积减到原来的四分之一" in stem
            f = Fraction(1, 4)
        q = c * u * (f if connected else 1)
        voltage = Fraction(q, c * f)
        sign = "增大" if voltage > u else "减小" if voltage < u else "不变"
        assert _plain(_final(row)) == f"偏角{sign}，{q}nC"
        assert (voltage == u) == connected and (q == c * u) != connected
        checked += 1
    assert checked == 4
    outputs = set()
    for stem, answer, step, raw in _trap_rows("u06.t07.s2"):
        d, v = map(int, re.search(r"初始板距 (\d+) mm，接 (\d+) V", stem).groups())
        area = Fraction(1, 4) if "四分之一" in stem else 1
        space = 2 * d if "加倍" in stem else Fraction(d, 2) if "减半" in stem else d
        voltage = v if "保持接通" in stem else v * space / (d * area)
        field = _magnitude(answer, "V/m")
        assert voltage * 1000 == field * space
        outputs.add(field)
    assert outputs == {1000, 2000, 4000, 8000}


def test_rotating_coil_signed_emf_and_trend_from_linkage():
    found = set()
    for s, answer, step, raw in _trap_rows("u11.t01.s2"):
        amplitude, angle = map(int, re.search(r"峰值为 (\d+) V.*?(\d+)°", s).groups())
        t = math.radians(angle)

        # Take a finite time interval on each side with unit angular velocity.
        def emf(z):
            h = 1e-5
            return amplitude * (math.cos(z - h) - math.cos(z + h)) / (2 * h)

        now = emf(t)
        soon = emf(t + 0.01)
        val, trend = answer.split("，")
        assert math.isclose(float(_magnitude(val, "V")), now, abs_tol=1e-7)
        assert abs(now - soon) > 1e-5 and trend == ("增大" if soon > now else "减小")
        if angle == 180:
            assert any(_plain(v) == "0V，增大" for v in step["options"].values())
            assert now == pytest.approx(0, abs=1e-7) and soon < 0
        found.add(angle)
    assert found == {30, 90, 180, 210}


def test_ac_quantity_must_determine_the_measurement():
    found = set()
    for row, _ in _bank_cases(H, "u11.t02.s1"):
        s = row["stem_zh_template"].replace("−", "-")
        out = _plain(_final(row))
        if "电压表" in s:
            peak = float(re.search(r"峰值为 (\d+)√2 V", s)[1]) * math.sqrt(2)
            power = math.fsum((peak * math.sin(math.tau * i / 64)) ** 2 for i in range(64)) / 64
            assert math.sqrt(power) == pytest.approx(10)
            assert out == "有效值，10V"
            found.add("rms")
        elif "焦耳热" in s:
            freq, coeff, r, t = map(
                float,
                re.search(r"频率 (\d+) Hz、峰值 (\d+)√2 A.*?(\d+) Ω.*?([\d.]+) s", s).groups(),
            )
            assert freq * t == 10
            heat = (
                math.fsum(
                    r * (coeff * math.sqrt(2) * math.sin(math.tau * freq * t * i / 1024)) ** 2
                    for i in range(1024)
                )
                * t
                / 1024
            )
            assert out.startswith("用有效值") and heat == pytest.approx(
                float(_magnitude(out.split("，")[1], "J"))
            )
            found.add("heat")
        elif "超限" in s:
            limit, c = map(int, re.search(r"上限为 (\d+) V.*有效值为 (\d+)√2 V", s).groups())
            assert c * math.sqrt(2) < limit < 2 * c
            assert out == f"峰值{2 * c}V，超限"
            found.add("peak")
        elif "极板" in s:
            period, t, plus, minus = map(int, re.findall(r"(\d+) (?:ms|mC)", s))
            assert 4 * t == 3 * period and plus == 2 * minus
            assert out == f"有向平均值{(plus - minus) / t:g}A，净流入{plus - minus}mC"
            found.add("charge")
        else:
            turns, rate = map(float, re.search(r"(\d+) 匝.*为 ([-.\d]+) Wb/s", s).groups())
            assert out == f"瞬时值，{-turns * rate:+g}V"
            found.add("instant")
    assert found == {"rms", "heat", "peak", "charge", "instant"}


def test_equal_and_unequal_rod_emfs_are_both_reachable():
    equal = Counter()
    for row in _boss_cases(H, "u10.boss10"):
        stem = row["stem_zh_template"]
        length, inner, b, angle, v = map(
            Fraction,
            re.search(
                r"长 ([\d.]+) m、内阻 ([\d.]+) Ω .*大小 ([\d.]+) T .*夹角为 (\d+)°，速率 (\d+) m/s",
                stem,
            ).groups(),
        )
        assert angle == 30 and "磁场" in stem and "向里" in stem
        tip = (
            v
            if "与第一次平移速度相等" in stem
            else int(re.search(r"自由端速率为 (\d+) m/s", stem)[1])
        )
        resistance = Fraction(re.search(r"接入 ([\d.]+) Ω", stem)[1])
        first, second, last = _values(row)
        eps = b * length * v / 2
        # Integrate piecewise using midpoint velocities. They are linear on each half.
        rot = sum(b * length / 2 * tip * x for x in (Fraction(1, 4), Fraction(3, 4)))
        assert first.startswith("右上端") and _magnitude(first.split("，")[1], "V") == eps
        assert _magnitude(second, "V") == rot
        load = tuple(map(Fraction, re.findall(r"([\d.]+) V", last)))
        assert load == tuple(e * resistance / (resistance + inner) for e in (eps, rot))
        equal[eps == rot] += 1
    assert equal == {True: 4, False: 4}


# These inputs are not the authored distractors. They exercise fallback
# classification and then retrieve the actual KC-specific offline question.
@pytest.mark.parametrize(
    "kid,origin,step_no,wrong,topic,context",
    [
        ("j_phys.u01.t01.s2", "bank", 1, "0.84", "整厘米", "端点"),
        ("j_phys.u01.t01.s3", "bank", 1, "0", "木块", "停表"),
        ("j_phys.u01.t01.s3", "bank", 1, "0.8", "表盘", "小盘"),
        ("j_phys.u01.t03.s2", "bank", 2, "0", "每秒", "路程"),
        ("j_phys.u01.t04.s2", "bank", 2, "0", "纵坐标", "速度图"),
        ("j_phys.u01.t06.s2", "bank", 1, "54", "计时", "路程"),
        ("j_phys.u01.t07.s2", "bank", 2, "0", "车头", "桥面"),
        ("j_phys.u02.t01.s3", "bank", 1, "0", "声源", "空气"),
        ("j_phys.u02.t05.s2", "bank", 1, "0", "障碍物", "单程"),
        ("j_phys.u02.t05.s3", "bank", 2, "0", "鸣笛", "折返"),
        ("j_phys.u03.t01.s4", "bank", 2, "0", "标定", "起点"),
        ("j_phys.u04.t01.s3", "bank", 1, "0", "声音", "时间差"),
        ("j_phys.u04.t03.s3", "bank", 2, "0", "法线", "反射"),
        ("j_phys.u05.t01.s2", "bank", 1, "0", "净质量", "换算"),
        ("j_phys.u05.t02.s2", "bank", 1, "0.24", "游码", "宽度"),
        ("j_phys.u05.t03.s3", "bank", 2, "0", "质量", "体积"),
        ("j_phys.u05.t04.s2", "bank", 2, "0", "斜率", "坐标"),
        ("j_phys.u05.t04.s3", "bank", 2, "0", "密度", "体积"),
        ("j_phys.u05.t05.s1", "bank", 2, "3", "量筒", "立方厘米"),
        ("j_phys.u05.t05.s2", "bank", 2, "0", "量筒", "密度"),
        ("j_phys.u05.t06.s1", "bank", 2, "0", "密度", "称量"),
        ("j_phys.u05.t07.s1", "bank", 1, "0", "铜料", "外形体积"),
        ("j_phys.u05.t07.s2", "bank", 2, "0", "空腔", "注满"),
        ("j_phys.u05.t07.s3", "bank", 2, "0", "熔化", "密度"),
        ("j_phys.u06.t03.s2", "bank", 2, "0.44", "空钩", "分度值"),
        ("j_phys.u06.t04.s3", "bank", 1, "0", "重力", "质量"),
        ("j_phys.u09.t07.s3", "bank", 1, "0", "牵引力", "有用功"),
        ("j_phys.u10.t04.s3", "bank", 1, "0", "干路", "量程"),
        ("j_phys.u10.t06.s2", "bank", 1, "0", "两灯", "指针"),
        ("j_phys.u10.t08.s3", "bank", 2, "206.4", "电阻箱", "倍率"),
        ("j_phys.u11.t01.s2", "bank", 2, "17.28", "铭牌", "读数"),
        ("j_phys.u11.t03.s3", "bank", 2, "0", "串联", "电压"),
        ("j_phys.u11.t04.s1", "bank", 1, "0", "铭牌", "发热丝"),
        ("h_phys.u04.t04.s2", "context_transfer", 2, "0", "半径", "线速度"),
        ("h_phys.u06.t06.s2", "bank", 2, "0", "电势差", "做的功"),
        ("h_phys.u08.t01.s3", "bank", 1, "0", "有向面积", "恒力"),
        ("h_phys.u10.t05.s3", "bank", 1, "0", "电极", "流速"),
        ("h_phys.u10.t06.s2", "context_transfer", 2, "-12", "磁场力", "速度"),
        ("h_phys.u10.t10.s2", "bank", 2, "0.8", "单匝", "磁通链"),
        ("h_phys.u10.t11.s3", "bank", 2, "0", "衰减", "储能"),
        ("h_phys.u10.t12.s2", "unseen", 1, "0", "平动", "回路电流"),
        ("h_phys.u10.t13.s2", "conceptual_trap_exam_twist", 2, "-1", "两根横杆", "电势"),
        ("h_phys.u11.t08.s2", "bank", 1, "-10", "电源", "节点"),
        ("h_phys.u11.t08.s2", "context_transfer", 2, "0", "输入电阻", "干路电流"),
        ("h_phys.u13.t01.s3", "bank", 2, "0", "光子", "波长"),
    ],
)
def test_unlisted_numbers_get_a_question_about_the_same_physical_process(
    kid,
    origin,
    step_no,
    wrong,
    topic,
    context,
):
    subject = kid.split(".")[0]
    spec = bank(subject)[kid]
    if origin == "bank":
        _, row, _ = next(_cases(spec))
    else:
        if origin != "unseen":
            (spec,) = [
                r["spec"]
                for r in records(subject, "variants")
                if r["sub_kc_id"] == kid and r["variant_family"] == origin
            ]
        row = spec["unseen_transfer"]
    step = row["steps"][step_no - 1]
    assert step["kc_id"] == kid and step["answer_type"] == "numeric"
    assert wrong not in step["distractor_misconceptions"]
    result = _grade(step, subject, wrong)
    assert not result.is_correct and result.misconception_code
    code = result.misconception_code
    followup = _followup(kid, step["step_id"], code)
    assert topic in followup and context in followup and "？" in followup
    assert not re.search(r"答案是|应得|直接填|正确选项|[0-9]", followup)
    assert _grade(step, subject, _response(step)).is_correct


def _check_reversed_measurement(step, subject, code):
    raw = _response(step)
    number = Fraction(raw.split()[0])
    assert number > 0 and "−" not in raw
    opposite = "-" + raw
    dm = step["distractor_misconceptions"]
    assert dm[opposite] == code
    assert len([x for x in dm if Fraction(x.split()[0]) == -number]) == 1
    # The mapping may improve the question, but must not turn a grader
    # false positive into an apparent pass by intercepting a special value.
    assert not _grade({**step, "distractor_misconceptions": {}}, subject, opposite).is_correct
    result = _grade(step, subject, opposite)
    assert not result.is_correct and result.misconception_code == code
    tip = _followup(step["kc_id"], step["step_id"], code)
    assert "？" in tip and not re.search(r"答案是|应选|[0-9]", tip)
    assert _grade(step, subject, raw).is_correct


@pytest.mark.parametrize(
    "suffix,transfer,steps,code",
    [
        ("u01.t01.s2", False, [1, 2], "jp_ruler_zero_offset_miss"),
        ("u01.t01.s3", False, [1], "jp_ruler_zero_offset_miss"),
        ("u01.t07.s2", False, [2], "jp_rel_motion_same_dir_err"),
        ("u01.t08.s1", False, [1, 2], "jp_rel_motion_ref_swap"),
        ("u01.t08.s2", False, [1, 2], "jp_rel_motion_ref_swap"),
        ("u03.t01.s4", False, [1], "jp_reading_parallax_div_err"),
        ("u06.t03.s2", False, [2], "jp_reading_parallax_div_err"),
        ("u11.t01.s2", False, [2], "jp_reading_parallax_div_err"),
        ("u04.t07.s2", False, [1, 2], "jp_convex_lens_focal_err"),
        ("u04.t10.s3", False, [1], "jp_convex_lens_focal_err"),
        ("u01.t06.s2", False, [2], "jp_avg_speed_arith_mean"),
        ("u05.t02.s2", False, [1], "jp_balance_scale_mass_err"),
        ("u05.t04.s2", False, [1, 2], "jp_density_exp_order_bias"),
        ("u05.t05.s1", False, [2], "jp_density_exp_order_bias"),
        ("u05.t06.s1", False, [1, 2], "jp_density_exp_order_bias"),
        ("u02.t01.s3", False, [2], "formula_misapplied"),
        ("u05.t02.s3", False, [2], "formula_misapplied"),
        ("u05.t07.s1", False, [2], "formula_misapplied"),
        ("u05.t07.s3", False, [2], "formula_misapplied"),
        ("u06.t04.s2", False, [2], "jp_gravity_dir_mass_mix"),
        ("u06.t04.s3", False, [2], "jp_gravity_dir_mass_mix"),
        ("u06.t07.s3", False, [1], "jp_gravity_dir_mass_mix"),
        ("u06.t08.s1", False, [2], "jp_net_force_motion_dir_err"),
        ("u06.t11.s1", False, [2], "jp_net_force_motion_dir_err"),
        ("u07.t04.s1", False, [1, 2], "jp_pressure_gauge_u_conn"),
        ("u07.t08.s2", False, [1, 3], "jp_buoyancy_weighing_swap"),
        ("u07.t08.s2", True, [3], "jp_buoyancy_weighing_swap"),
        ("u07.t08.s4", False, [1], "jp_buoyancy_weighing_swap"),
        ("u07.t12.s2", False, [2], "jp_ice_melt_level_err"),
        ("u07.t12.s4", False, [1], "jp_action_reaction_vs_balance"),
        ("u09.t04.s1", False, [1, 2], "jp_specific_heat_dt_err"),
        ("u09.t04.s2", False, [2], "jp_specific_heat_dt_err"),
        ("u09.t05.s3", False, [1, 2], "jp_specific_heat_dt_err"),
        ("u09.t07.s2", False, [1], "jp_specific_heat_dt_err"),
        ("u11.t07.s3", False, [1], "jp_specific_heat_dt_err"),
        ("u10.t04.s3", False, [2], "jp_series_parallel_id_err"),
        ("u10.t06.s2", False, [2], "jp_series_parallel_id_err"),
        ("u10.t06.s3", False, [1, 2], "jp_series_parallel_id_err"),
        ("u10.t09.s3", False, [1], "jp_ohm_local_mismatch"),
        ("u11.t06.s1", False, [2], "jp_ohm_local_mismatch"),
        ("u11.t09.s2", False, [2], "jp_joule_non_pure_r_err"),
    ],
)
def test_reversed_difference_and_magnitude_use_the_measurement_or_force_model(
    suffix, transfer, steps, code
):
    spec = bank(J)[f"{J}.{suffix}"]
    cases = [spec["unseen_transfer"]] if transfer else [row for row, _ in _bank_cases(J, suffix)]
    assert cases
    for row in cases:
        for n in steps:
            t = row["steps"][n - 1]
            _check_reversed_measurement(t, J, code)
            if code == "jp_gravity_dir_mass_mix":
                assert "重力" in t["prompt_zh"] and "大小" in t["prompt_zh"]
            if code == "jp_convex_lens_focal_err":
                assert "刻度尺" not in _followup(t["kc_id"], t["step_id"], code)


def test_thin_lens_sign_and_screen_position_are_consistent():
    for suffix in ("u04.t07.s2", "u04.t10.s3"):
        for row, p in _bank_cases(J, suffix):
            u, f = Fraction(p["u_cm"]), Fraction(p["f_cm"])
            gap, distance = _numbers(row)
            assert u > f > 0 and gap == u - f
            # The similar triangles on either side of the optical centre
            # give the same magnification as those based at the focus.
            v = distance if suffix == "u04.t07.s2" else distance - u
            assert v > f and v / u == (v - f) / f
            if u == 2 * f:
                assert v == u
            else:
                assert (v - 2 * f) * (u - 2 * f) < 0
            first = row["steps"][0]
            rejected = _grade(first, J, str(f - u))
            assert (
                not rejected.is_correct
                and rejected.misconception_code == "jp_convex_lens_focal_err"
            )
            assert "焦" in _followup(first["kc_id"], "s1", rejected.misconception_code)


def test_electric_work_reversing_path_and_charge_are_independent():
    seen = Counter()
    for row, p in _senior_rows("u06.t06.s2"):
        stem = row["stem_zh_template"].replace("−", "-")
        backwards = "从 B 移到 A" in stem
        assert ("-" + str(p["q"]) + " C" in stem) == backwards
        seen[backwards] += 1
        length = Fraction(str(p["x0"]))
        # Integrate the linear field by two exact midpoint rectangles.
        left, right = Fraction(p["Em"], 4), Fraction(3 * p["Em"], 4)
        drop = (left + right) * length / 2
        signed_q = -p["q"] if backwards else p["q"]
        directed_drop = -drop if backwards else drop
        potential, work = _numbers(row)
        assert potential == drop and work == signed_q * directed_drop > 0
        assert signed_q * (-directed_drop) == -work
        last = row["steps"][-1]
        _check_reversed_measurement(last, H, "hp_ep_neg_charge_phi_err")
        assert "电势" in last["why_zh"] and "分量" in last["why_zh"]
    assert set(seen) == {True, False}
    # The first transfer reverses only the sign of the charge. The last
    # has zero signed area over the whole path but not over the first half.
    original, reverse, axis = _senior_specs("u06.t06.s2")
    assert _numbers(original["unseen_transfer"]) == [12 - (-3), -2 * 15]
    assert _numbers(reverse["unseen_transfer"]) == [20 * 2 - 10 * 3, -4 * 10]
    assert _numbers(axis["unseen_transfer"]) == [0, 3 * (-6) * 2 / 2]


def test_force_time_integral_uses_one_force_and_preserves_signed_parts():
    for row, p in _senior_rows("u08.t01.s3"):
        mean, impulse = _numbers(row)
        t, f = p["t"], p["Fm"]
        # Equal-area rectangle over the given duration.
        assert 2 * impulse == f * t and mean * t == impulse > 0
        for step in row["steps"]:
            _check_reversed_measurement(step, H, "hp_vector_sign_unassigned")
    reversal, plateau, pulse = [s["unseen_transfer"] for s in _senior_specs("u08.t01.s3")]
    # F decreases by 2 N each second and crosses zero at t = 3 s.
    positive = 6 * 3 / 2
    negative = -2 * 1 / 2
    assert _numbers(reversal) == [(positive + negative) / 4, positive + negative]
    assert not _grade(reversal["steps"][-1], H, str(int(positive - negative))).is_correct
    assert _numbers(plateau) == [8 * 2 / 2, 8 * 2 / 2 + 8 * 3]
    assert _numbers(pulse) == [9 / Fraction("0.6"), 18 / Fraction("0.6")]
    for row in (reversal, plateau, pulse):
        for step in row["steps"]:
            _check_reversed_measurement(step, H, "hp_vector_sign_unassigned")


def test_uniform_flow_open_circuit_and_loaded_readings_are_distinct():
    for row, p in _senior_rows("u10.t05.s3"):
        b, d, v, r, load = (Fraction(str(p[k])) for k in ("B", "d", "v", "r", "R"))
        emf, terminal = _numbers(row)
        assert {"V"} == {step["unit_suffix"] for step in row["steps"]}
        # Sum the transverse field on four equal strips. A rotating rod
        # with the same end speed has a linear profile and a different emf.
        flat = sum(b * v * (d / 4) for _ in range(4))
        rod = sum(b * v * Fraction(2 * j + 1, 8) * (d / 4) for j in range(4))
        assert emf == flat == 2 * rod > 0
        assert r > 0 and load > 0
        _six_significant(terminal, (emf / r) / (1 / r + 1 / load))
        current = terminal / load
        assert abs(float(emf - current * r - terminal)) < 1e-5 * float(emf)
        assert 0 < terminal < emf
        first, last = row["steps"]
        for candidate in (rod, 2 * flat):
            wrong = _grade(first, H, format(float(candidate), ".12g"))
            assert not wrong.is_correct and wrong.misconception_code == "formula_misapplied"
            query = _followup(first["kc_id"], first["step_id"], wrong.misconception_code)
            assert "流速" in query and "间距" in query
        assert "流速相同" in first["why_zh"]
        missed = _grade(last, H, _response(first))
        assert not missed.is_correct and missed.misconception_code == "hp_internal_res_omitted"
    flow, loaded, tube = [s["unseen_transfer"] for s in _senior_specs("u10.t05.s3")]
    assert _numbers(flow) == [Fraction(1, 5), -Fraction(1, 5)]
    i, r = _numbers(loaded)
    assert i * 6 == Fraction("0.45") and i * (6 + r) == Fraction("0.6")
    v, q = _numbers(tube)
    assert v * Fraction("0.4") * Fraction("0.2") == Fraction("0.24")
    assert q == v * Fraction("3.14") * Fraction("0.1") ** 2


def test_rl_current_time_scale_is_twice_the_magnetic_energy_time_scale():
    for row, p in _senior_rows("u10.t11.s3"):
        inductance = Fraction(str(p["L"]))
        r, i = p["R"], p["I0"]
        energy, tau = _numbers(row)
        assert inductance == r * tau and tau > 0
        assert 2 * energy == inductance * i * i
        # Integrating the decaying resistor power gives the initial energy.
        rate = 2 * r / inductance
        assert i * i * r / rate == energy
        assert math.exp(float(-rate * tau)) == pytest.approx(math.exp(-2))
        wrong = _grade(row["steps"][1], H, format(float(1 / rate), ".12g"))
        assert not wrong.is_correct and wrong.misconception_code == "formula_misapplied"
        tip = _followup(row["steps"][1]["kc_id"], "s2", wrong.misconception_code)
        assert "磁能" in tip and "电流" in tip and "灯" not in tip
    original, wire, halving = [s["unseen_transfer"] for s in _senior_specs("u10.t11.s3")]
    assert _numbers(original) == [16, 16 / 2**2]
    assert _numbers(wire) == [Fraction("0.6") / (1 + 2), 9 * 2 / (1 + 2)]
    current, released = _numbers(halving)
    assert current == Fraction(5, 2**2)
    assert released + Fraction("0.8") * current**2 / 2 == 10


def test_reactance_question_distinguishes_the_probe_from_the_actual_change():
    for row, _ in _senior_rows("u11.t02.s4"):
        probe, application = row["steps"]
        assert re.search(r"提高频率|频率调高", probe["prompt_zh"])
        assert "固定" in probe["prompt_zh"]
        assert "感抗增大，容抗减小" in _response(probe)
        for t in (probe, application):
            assert "hp_self_induct_flash_cond_err" not in t["distractor_misconceptions"].values()
        assert "变短" == probe["hints"][1]["sub_expected"]
    seen = set()
    for stem, row, step in _contexts("u11.t02.s4"):
        coil = "串联电感" in stem
        half = "频率减半" in stem
        assert half or ("电感量加倍" if coil else "电容量加倍") in stem
        assert "回到题设" in step["prompt_zh"]
        # R = 3 and initial |X| = 4, total voltage fixed at 5 V rms.
        ratio = Fraction(1, 2) if half else 2
        x = 4 * ratio if coil else 4 / ratio
        watts = Fraction(25 * 3) / (9 + x**2)
        assert _response(step) == ("增大" if watts > 3 else "减小")
        seen.add((coil, half))
    assert seen == {(True, True), (True, False), (False, True), (False, False)}


def test_actual_switch_off_compares_lamp_power_to_its_previous_value():
    ratios = set()
    for spec in _senior_specs("u10.t11.s2"):
        transfer = spec["unseen_transfer"]
        first, last = transfer["steps"]
        current = Fraction(re.search(r"同向电流为([\d.]+) A", transfer["stem_zh"])[1])
        lamp_before = Fraction(re.search(r"正向([\d.]+) A", transfer["stem_zh"])[1])
        assert lamp_before == 1
        tip = _wrong_choice(first, "必须保持灯原有电流", "hp_self_induct_flash_cond_err")
        assert "灯" in tip and "瞬时功率" in tip and "线圈电流" in tip
        after = Fraction(_plain(_response(last)).removesuffix("A"))
        assert after == -current
        ratios.add((after / lamp_before) ** 2)
        assert (abs(after) > lamp_before) == (current > lamp_before)
    assert ratios == {Fraction(1, 4), 1, 4}


@pytest.mark.parametrize("subject", SUBJECTS)
def test_all_retained_misconception_codes_route_from_each_indexed_step(subject):
    # Older tutor sessions may still refer to codes not used in today's options.
    for tree in records(subject, "trees"):
        kid = tree["sub_kc_id"]
        for code, entry in tree["misconception_index"].items():
            for sid in tree["step_branch_index"]:
                reply = _followup(kid, sid, code)
                assert reply == _plain(entry["socratic_zh"]), (kid, sid, code)
                assert not re.search(r"应选[ABCD]|正确选项是|答案是[ABCD]", reply), (kid, sid, code)


@pytest.mark.parametrize(
    "boss,transfer,number,kid,code,first,second",
    [
        (
            "j_phys.u01.boss01",
            False,
            3,
            "j_phys.u01.t03.s1",
            "jp_rel_motion_ref_swap",
            "载体",
            "地面",
        ),
        (
            "j_phys.u02.boss03",
            True,
            1,
            "j_phys.u02.t03.s1",
            "jp_echo_roundtrip_half_miss",
            "直达声",
            "反射声",
        ),
        (
            "j_phys.u03.boss04",
            False,
            1,
            "j_phys.u03.t04.s3",
            "jp_phase_change_heat_dir",
            "蒸气",
            "能量",
        ),
        ("j_phys.u04.boss06", True, 2, "j_phys.u04.t08.s1", "jp_color_ir_uv_mix", "光屏", "颜色"),
        (
            "j_phys.u04.boss08",
            False,
            2,
            "j_phys.u04.t08.s2",
            "jp_lens_dynamic_dir_err",
            "光心",
            "左右",
        ),
        (
            "j_phys.u06.boss05",
            False,
            1,
            "j_phys.u06.t07.s1",
            "jp_inertia_force_miscon",
            "两个拉力",
            "合力",
        ),
        (
            "j_phys.u07.boss06",
            False,
            2,
            "j_phys.u07.t06.s3",
            "jp_bernoulli_flow_p_invert",
            "气流",
            "静压",
        ),
        (
            "j_phys.u07.boss06",
            False,
            3,
            "j_phys.u07.t08.s1",
            "jp_liquid_depth_from_bottom",
            "上下表面",
            "水面",
        ),
        (
            "j_phys.u08.boss02",
            False,
            3,
            "j_phys.u08.t02.s1",
            "jp_ke_pe_factor_miss",
            "动能",
            "势能",
        ),
        (
            "j_phys.u08.boss08",
            False,
            3,
            "j_phys.u08.t10.s1",
            "jp_pulley_rope_n_count",
            "轮架",
            "自由端",
        ),
        (
            "j_phys.u09.boss03",
            False,
            2,
            "j_phys.u09.t03.s1",
            "jp_specific_heat_dt_err",
            "温度",
            "吸热",
        ),
        (
            "j_phys.u10.boss05",
            False,
            1,
            "j_phys.u10.t04.s3",
            "jp_meter_range_5x_read_err",
            "干路",
            "每格",
        ),
        (
            "j_phys.u11.boss05",
            False,
            1,
            "j_phys.u11.t05.s3",
            "jp_rheostat_slide_dir_err",
            "接线柱",
            "电阻丝",
        ),
        (
            "j_phys.u12.boss03",
            False,
            2,
            "j_phys.u12.t02.s4",
            "jp_reading_parallax_div_err",
            "磁体间距",
            "校零",
        ),
        (
            "j_phys.u12.boss03",
            False,
            2,
            "j_phys.u12.t03.s1",
            "jp_reading_parallax_div_err",
            "电流",
            "零点",
        ),
        (
            "h_phys.u01.boss04",
            False,
            2,
            "h_phys.u01.t04.s1",
            "hp_kinematics_avg_v_err",
            "时间中点",
            "位移中点",
        ),
        (
            "h_phys.u02.boss03",
            False,
            3,
            "h_phys.u02.t04.s1",
            "hp_vector_sign_unassigned",
            "平衡",
            "摩擦力",
        ),
        (
            "h_phys.u03.boss10",
            False,
            2,
            "h_phys.u03.t08.s4",
            "hp_conveyor_crit_fric_err",
            "同速",
            "静摩擦",
        ),
        (
            "h_phys.u04.boss09",
            False,
            3,
            "h_phys.u04.t09.s2",
            "hp_over_under_weight_v_a",
            "极点",
            "自转轴",
        ),
        (
            "h_phys.u05.boss06",
            True,
            1,
            "h_phys.u05.t05.s3",
            "hp_rope_proj_vel_decomp",
            "绳长",
            "速率",
        ),
        (
            "h_phys.u06.boss01",
            False,
            3,
            "h_phys.u06.t01.s1",
            "hp_force_parallelogram_err",
            "电性",
            "感应电荷",
        ),
        (
            "h_phys.u06.boss09",
            False,
            2,
            "h_phys.u06.t08.s2",
            "hp_coulomb_field_dir_err",
            "电子",
            "电性",
        ),
        (
            "h_phys.u07.boss05",
            False,
            1,
            "h_phys.u07.t04.s3",
            "hp_ohmmeter_zero_recal_miss",
            "电池",
            "表笔",
        ),
        (
            "h_phys.u08.boss01",
            False,
            3,
            "h_phys.u08.t01.s1",
            "hp_impulse_thm_net_force",
            "竖直动量",
            "重力冲量",
        ),
        (
            "h_phys.u09.boss05",
            False,
            3,
            "h_phys.u09.t05.s2",
            "hp_wave_interf_path_diff_err",
            "缝宽",
            "暗纹",
        ),
        (
            "h_phys.u10.boss01",
            False,
            2,
            "h_phys.u10.t01.s1",
            "hp_lorentz_work_nonzero",
            "磁场方向",
            "电性",
        ),
        (
            "h_phys.u10.boss07",
            False,
            1,
            "h_phys.u10.t07.s1",
            "hp_lenz_induce_b_dir_err",
            "试触",
            "流入端子",
        ),
        (
            "h_phys.u10.boss11",
            False,
            2,
            "h_phys.u10.t09.s1",
            "hp_internal_res_omitted",
            "引线",
            "电压降",
        ),
        (
            "h_phys.u11.boss01",
            False,
            3,
            "h_phys.u11.t01.s1",
            "hp_ac_rms_non_sine_root2",
            "周期",
            "发热",
        ),
        (
            "h_phys.u12.boss06",
            True,
            2,
            "h_phys.u12.t05.s2",
            "hp_disp_vs_dist_scalar_err",
            "曝光",
            "路径",
        ),
        (
            "h_phys.u13.boss01",
            False,
            3,
            "h_phys.u13.t01.s1",
            "hp_wave_interf_path_diff_err",
            "频率",
            "路径",
        ),
    ],
)
def test_fusion_errors_reach_the_relevant_physical_questions(
    boss,
    transfer,
    number,
    kid,
    code,
    first,
    second,
):
    subject = boss.split(".")[0]
    (spec,) = [r["spec"] for r in records(subject, "boss") if r["boss_id"] == boss]
    touched = set()
    for i, row, _ in _cases(spec):
        if (i < 0) != transfer:
            continue
        step = row["steps"][number - 1]
        assert kid in {spec["sub_kc_id"], step["kc_id"]}
        options = step.get("options") or {}
        matched = [key for key, c in step["distractor_misconceptions"].items() if c == code]
        assert matched, (boss, i, number, code)
        for key in matched:
            wrong = options.get(key, key)
            result = _grade(step, subject, wrong)
            assert not result.is_correct and result.misconception_code == code
            q = _followup(kid, step["step_id"], result.misconception_code)
            assert first in q and second in q and "？" in q, (boss, i, wrong, q)
            assert _plain(_response(step)) not in q, (boss, i, q)
            touched.add(i)
        assert _grade(step, subject, _response(step)).is_correct
    assert touched


def test_electron_exchange_reverses_force_and_drift_but_not_speed():
    cases = {}
    for row in _boss_cases(H, "u06.boss09"):
        stem = row["stem_zh_template"]
        cap, area, gap, t1, t2, m, transferred = _given_numbers(row)
        assert all(
            u in stem for u in ["μF", "μC", "mg", "−1 nC", "先向右", "再等强向左", "中点静止"]
        )
        assert m > 0 and gap > 0 and t1 == t2 > 0
        q = transferred if "小珠失去" in stem else -transferred
        assert ("小珠得到" in stem) == (q < 0)
        speed_mm = q * (area / cap) * t1 / (gap * m)  # nC, mg, m/s² to mm/s
        dx_mm = speed_mm * (t1 + t2) / 2
        assert 0 < abs(dx_mm) < 500 * gap
        voltage, force, speed, end = _values(row)
        assert _magnitude(voltage, "V") * cap == area
        charge, which = force.split("，")
        side = "向右" if q > 0 else "向左"
        assert _magnitude(charge, "nC") == q and which == "电场力" + side
        assert _magnitude(speed.split("，")[0], "mm/s") == abs(speed_mm) and "动能增大" in speed
        state, path = end.split("，")
        assert state == "速度为零" and path.startswith(side)
        assert _magnitude(path.removeprefix(side), "mm") == abs(dx_mm)
        cases.setdefault(area, set()).add(dx_mm)
    assert len(cases) == 4 and all(len(pair) == 2 and sum(pair) == 0 for pair in cases.values())


def test_magnetic_force_and_centre_reverse_together_for_opposite_ions():
    cases = {}
    for row in _boss_cases(H, "u10.boss01"):
        stem = row["stem_zh_template"]
        length, current, push, scale, base, speed = _given_numbers(row)
        assert "向右" in stem and "受向上的安培力" in stem and "水平向右射入" in stem
        assert base == 10 and "10⁶ C/kg" in stem
        positive = "正离子的" in stem
        assert ("负离子的" in stem) != positive
        field, force, centre = _values(row)
        B = push / (current * length)
        side = "上" if positive else "下"
        assert _magnitude(field.split("，")[0], "T") == B and "向里" in field
        assert force == "纸面内向" + side
        position, distance = centre.split("，")
        radius = _magnitude(distance, "m")
        assert position == side + "方" and radius * scale * base**6 * B == speed
        cases.setdefault(B, {})[positive] = radius
    assert len(cases) == 4 and all(r[True] == r[False] for r in cases.values())


def test_hypothetical_current_and_actual_induction_use_the_same_calibration():
    seen = set()
    for row in _boss_cases(H, "u10.boss07"):
        stem = row["stem_zh_template"]
        turns, area, dt, start, end, resistance, limit = _given_numbers(row)
        assert "正法线向纸外" in stem and "外磁场垂直纸面向外" in stem
        assert "顺时针电流从甲端流入" in stem
        assert "若线圈中产生逆时针电流" in row["steps"][0]["prompt_zh"]
        trial = re.search("从甲端流入时指针向([左右])", stem)[1]
        opposite = "左" if trial == "右" else "右"
        change = 1000 * area * (end - start)
        # With the positive normal pointing out, a flux increase induces clockwise current.
        real = trial if change > 0 else opposite
        hypothetical, flux, actual = _values(row)
        voltage, direction = actual.split("，")
        assert hypothetical == "向" + opposite + "偏"
        assert _magnitude(flux, "mWb") == change and change != 0
        emf = _magnitude(voltage, "mV")
        assert emf * dt == turns * abs(change) and direction == "向" + real
        assert emf * 1000 <= limit * resistance
        seen.add((change > 0, trial))
    assert seen == {(True, "右"), (False, "右"), (False, "左")}


def test_voltmeter_lead_path_selects_the_segment_but_not_total_ring_heat():
    by_flux = {}
    for row in _boss_cases(H, "u10.boss11"):
        stem = row["stem_zh_template"]
        short, long, dt, change = _given_numbers(row)
        assert "mWb" in stem and 0 < short < long and "不包围变化磁通" in stem
        via_short = "表线紧贴短段" in stem
        assert via_short != ("表线紧贴长段" in stem)
        emf, reading, after = _values(row)
        current_ma = change / (dt * (short + long))
        mV = _magnitude(reading, "mV")
        assert mV == current_ma * (short if via_short else long)
        assert _magnitude(emf, "mV") == change / dt
        heat, state = after.split("，")
        microJ = _magnitude(heat, "μJ")
        assert microJ == current_ma**2 * (short + long) * dt and state == "降为零"
        by_flux.setdefault(change, {})[via_short] = (mV, microJ, dt)
    assert len(by_flux) == 4
    for change, results in by_flux.items():
        a, heat1, t1 = results[True]
        b, heat2, t2 = results[False]
        assert t1 == t2 and (a + b) * t1 == change and heat1 == heat2


@pytest.mark.parametrize("subject,counts", [(J, (45, 41, 42)), (H, (47, 186, 46))])
def test_template_fallback_errors_have_model_questions_at_their_v2_kc(subject, counts):
    from deeptutor.services.practice.step_scaffold_runtime import (
        _build_fallback_spec_from_kc_template,
    )

    registry = get_atlas_registry()
    coverage = Counter()
    legacy = [kid for kid in KC_TEMPLATE_REGISTRY if kid.startswith(subject + ".m")]
    for requested in [*bank(subject), *legacy]:
        if requested in legacy:
            # A v1 id has no tree of its own. Resolve it as the diagnostic renderer does.
            target = registry.resolve_v2_kc_ids(requested)[0]
            source = "legacy"
        else:
            source = "dedicated" if requested in KC_TEMPLATE_REGISTRY else "via_legacy"
            target = requested
        kc = registry.get_kc(target)
        template = next(
            (key for key in (requested, *kc.legacy_v1_kc_ids) if key in KC_TEMPLATE_REGISTRY), None
        )
        for mode in ("L1", "L2"):
            for seed in range(20):
                spec = _build_fallback_spec_from_kc_template(
                    atlas_kc_id=requested, kc=kc, mode=mode, seed=seed
                )
                if not template:
                    assert spec is None
                    coverage["bank_only"] += 1
                    continue
                assert spec and spec.atlas_kc_id == requested
                (step,) = spec.steps
                choices = step.options
                assert choices[step.expected_answer] == spec.final_answer
                assert len(step.distractor_misconceptions) == 3
                assert step.hints and step.hints[0].prompt_zh
                clean = _plain(spec.final_answer).replace(r"\cdot", "·")
                if len(clean) > 1:
                    assert clean not in _plain(step.hints[0].prompt_zh).replace(r"\cdot", "·"), (
                        target,
                        template,
                        mode,
                        seed,
                    )
                for key, code in step.distractor_misconceptions.items():
                    assert key != step.expected_answer and key in choices
                    query = _followup(target, step.step_id, code)
                    expected = _plain(spec.final_answer)
                    if len(expected) > 1:
                        assert expected not in query, (target, template, mode, seed, code)
                    coverage[source] += 1
    assert tuple(coverage[x] for x in ("dedicated", "via_legacy", "legacy")) == tuple(
        n * 2 * 20 * 3 for n in counts
    )
    assert coverage["bank_only"] == (len(bank(subject)) - sum(counts[:2])) * 2 * 20


@pytest.mark.parametrize(
    "kid,code,left,right",
    [
        ("j_phys.u08.t02.s1", "jp_mech_energy_conserv_fric", "动能", "势能"),
        ("j_phys.u11.t05.s3", "jp_short_open_state_mix", "接线柱", "电阻丝"),
    ],
)
def test_saved_misconceptions_keep_their_original_context(kid, code, left, right):
    # Previously recorded errors still link to the original subject-specific question.
    for step in bank(J)[kid]["steps"]:
        text = _followup(kid, step["step_id"], code)
        assert left in text and right in text and "？" in text


def _check_wrong_turn(spec, mode, number, forbidden, required, *, entry=None):
    entry = entry or spec.atlas_kc_id
    registry = get_atlas_registry()
    target = spec.steps[number - 1]
    options = target.options or {}
    right = options.get(target.expected_answer, target.expected_answer)
    reached = set()
    for key, code in target.distractor_misconceptions.items():
        # L2 can move the learner back a step on an error. Isolate each submission.
        runtime = StepScaffoldRuntime(registry=registry)
        sid = f"feedback-{spec.problem_id}-{number}-{key}"
        view = runtime.start_session(
            atlas_kc_id=entry, mode=mode, language="zh", seed=0, session_id=sid, problem_spec=spec
        )

        # The start response assigns fresh letters. Select by visible text first.
        def displayed_answer(step, raw, position):
            if not step.options:
                return raw
            body = step.options[raw]
            shown = view["steps"][position]["options"]
            (letter,) = [x for x, text in shown.items() if _plain(text) == _plain(body)]
            return letter

        for pos, step in enumerate(spec.steps[: number - 1]):
            progress = runtime.submit_step(
                session_id=sid,
                step_id=step.step_id,
                answer=displayed_answer(step, step.expected_answer, pos),
                confidence="certain",
            )
            assert progress["is_correct"]
        outcome = runtime.submit_step(
            session_id=sid,
            step_id=target.step_id,
            answer=displayed_answer(target, key, number - 1),
            confidence="certain",
        )
        assert not outcome["is_correct"] and outcome["misconception_code"] == code
        assert not outcome["session_completed"] and not outcome["verified_attempts_incremented"]
        bridge = outcome["feedback_zh"]
        assert bridge and bridge == outcome["bridge_zh"]
        assert forbidden not in _plain(bridge), (spec.problem_id, number, key, bridge)
        for kid in {entry, spec.atlas_kc_id, target.kc_id}:
            q = _followup(kid, target.step_id, code)
            assert "？" in q and _plain(right) not in q
            for term in required:
                if term in q:
                    reached.add(term)
    assert set(required) == reached, (spec.problem_id, number, required, reached)


@pytest.mark.parametrize(
    "suffix,transfer,number,forbidden,required",
    [
        ("u02.t01.s2", True, 2, "真空不能传声", ("抽气", "传声")),
        ("u05.t05.s4", True, 2, "挂壁", ("水滴", "补到同一刻线")),
        ("u05.boss06", True, 1, "挂壁", ("沉坠", "量筒")),
        ("u07.t06.s2", True, 2, "760", ("山脚", "气压")),
        ("u07.t08.s2", False, 3, "沉底", ("拉力", "排开水")),
        ("u07.boss07", True, 2, "挂壁", ("溢水口", "收集量")),
        ("u07.t11.s3", True, 2, "上小下大", ("截面积", "间隔")),
        ("u08.t03.s1", True, 2, "动能减小", ("水", "研究对象")),
        ("u08.boss02", False, 3, "机械能必减小", ("势能", "提升")),
        ("u10.t13.s2", False, 1, "示数变大必是", ("电阻", "通路")),
        ("u10.t13.s3", True, 2, "有示数处断路", ("分到的", "电压")),
        ("u11.t01.s1", True, 2, r"3.6\times10^6", ("小时", "瓦")),
        ("u11.t03.s1", False, 2, "40W", ("额定", "照明条件")),
        ("u11.boss05", False, 1, "单灯", ("接线柱", "电阻丝")),
        ("u11.t11.s2", False, 1, "有示数处断路", ("零线", "火线")),
    ],
)
def test_junior_feedback_does_not_supply_the_result_or_switch_models(
    suffix, transfer, number, forbidden, required
):
    ref = J + "." + suffix
    if ".boss" in ref:
        (row,) = [r for r in records(J, "boss") if r["boss_id"] == ref]
        raw = row["spec"]
        primary = _materialize_variant_row_spec(raw["sub_kc_id"], row, seed=0, variant_index=0)
    else:
        raw = bank(J)[ref]
        primary = get_atlas_registry().get_sub_kc_bank_spec(ref, seed=0)
    if transfer:
        spec = _normalize_raw_transfer_entry(
            raw["unseen_transfer"], atlas_kc_id=raw["sub_kc_id"], subject_id=J
        )
    else:
        spec = primary
    _check_wrong_turn(
        spec, "L2" if transfer else "L1", number, forbidden, required, entry=raw["sub_kc_id"]
    )


@pytest.mark.parametrize(
    "suffix,variant,transfer,number,forbidden,required",
    [
        ("u01.t04.s2", 2, True, 1, "0.1", ("计数点", "普通点")),
        ("u03.t04.s2", 0, False, 2, r"\cdot", ("基本单位", "前缀")),
        ("u03.t04.s2", 1, False, 2, r"\cdot", ("定义式", "质量")),
        ("u03.t04.s2", 2, False, 2, r"\cdot", ("时间", "物理量")),
        ("u07.t02.s2", 1, True, 1, "0.05", ("分度值", "游标")),
        ("u07.t02.s3", 2, True, 1, "0.01", ("整圈", "长度")),
        ("u09.t05.s4", 0, False, 2, "质点只在", ("正延迟", "相位")),
        ("u10.t11.s2", 0, False, 1, "闪亮", ("电流", "闭合回路")),
        ("u10.t11.s2", 1, False, 2, "闪亮", ("闭合回路", "功率")),
        ("u10.t11.s3", 0, False, 2, "闪亮", ("电流", "磁能")),
        ("u10.t11.s3", 2, True, 2, "机械能才守恒", ("转化量", "电流")),
        ("u11.t02.s3", 0, False, 1, "BS", ("匝数", "正法线")),
        ("u11.t07.s2", 0, False, 2, "电容器", ("周期", "开平方")),
        ("u12.t03.s1", 2, True, 2, "273.15", ("温度", "终点")),
        ("u12.boss01", 0, False, 1, "液体分子", ("颗粒", "流动")),
        ("u12.boss06", 0, False, 1, "液体分子", ("观察窗", "晶粒")),
        ("u12.boss06", 0, False, 2, "液体分子", ("微粒", "碰撞")),
        ("u12.boss06", 0, True, 2, "液体分子", ("烟粒", "曝光")),
        ("u12.boss07", 0, False, 2, "液体分子", ("熔化", "共存")),
    ],
)
def test_senior_feedback_uses_the_experimental_conditions_and_avoids_spoilers(
    suffix,
    variant,
    transfer,
    number,
    forbidden,
    required,
):
    ref = H + "." + suffix
    if ".boss" in ref:
        (record,) = [r for r in records(H, "boss") if r["boss_id"] == ref]
    elif variant:
        family = ("context_transfer", "conceptual_trap_exam_twist")[variant - 1]
        (record,) = [
            r
            for r in records(H, "variants")
            if r["sub_kc_id"] == ref and r["variant_family"] == family
        ]
    else:
        record = None
    raw = record["spec"] if record else bank(H)[ref]
    if transfer:
        spec = _normalize_raw_transfer_entry(
            raw["unseen_transfer"], atlas_kc_id=raw["sub_kc_id"], subject_id=H
        )
    elif record:
        spec = _materialize_variant_row_spec(
            raw["sub_kc_id"], record, seed=0, variant_index=max(0, variant - 1)
        )
    else:
        spec = get_atlas_registry().get_sub_kc_bank_spec(ref, seed=0)
    _check_wrong_turn(
        spec, "L2" if transfer else "L1", number, forbidden, required, entry=raw["sub_kc_id"]
    )


@pytest.mark.parametrize("suffix", ["u09.t05.s4", "u10.t11.s3", "u11.t07.s2"])
def test_wave_decay_and_tuning_retain_each_distractor_through_placement(suffix):
    kid = H + "." + suffix
    registry = get_atlas_registry()
    for seed in range(20):
        step = registry.get_sub_kc_bank_spec(kid, seed=seed).steps[-1]
        item = registry.render_diagnostic_item("diag." + kid, seed=seed)
        assert (
            len(step.distractor_misconceptions)
            == len(set(step.distractor_misconceptions.values()))
            == 3
        )
        for key, code in step.distractor_misconceptions.items():
            # The placement renderer appends the unit to numeric choices.
            if step.options:
                wrong = step.options[key]
            else:
                assert suffix == "u10.t11.s3"
                wrong = f"{key} s"
            assert wrong in item.options.values()
            assert _grade_placement_response(item, wrong) == (False, code), (kid, seed, wrong)
            question = _followup(kid, step.step_id, code)
            assert "？" in question


@pytest.mark.parametrize(
    "subject,n,wrong,extra,branches", [(J, 95, 574, 363, 201), (H, 115, 690, 429, 292)]
)
def test_boss_transfer_distractors_can_be_queried_at_each_of_the_three_kc_scopes(
    subject,
    n,
    wrong,
    extra,
    branches,
):
    # Session state, the normalized transfer entry and the current step may name
    # different members of one fusion. Exercise the real lookup at each member.
    checked = Counter()
    pairs = set()
    for boss in records(subject, "boss"):
        parent = boss["spec"]["sub_kc_id"]
        raw = boss["spec"]["unseen_transfer"]
        spec = _normalize_raw_transfer_entry(raw, atlas_kc_id=parent, subject_id=subject)
        nested = spec.atlas_kc_id
        assert parent != nested and {parent, nested} <= set(boss["fused_sub_kc_ids"])
        checked["boss"] += 1
        for step, row in zip(spec.steps, raw["steps"], strict=True):
            assert step.kc_id == row["kc_id"] and step.step_id == row["step_id"]
            assert step.distractor_misconceptions == row["distractor_misconceptions"]
            assert step.distractor_misconceptions
            right = _plain(_response(row))
            assert right
            for key, code in step.distractor_misconceptions.items():
                wrong_text = (step.options or {}).get(key, key)
                result = _grade(row, subject, wrong_text)
                assert not result.is_correct and result.misconception_code == code
                for kid in {parent, nested, step.kc_id}:
                    prompt = _followup(kid, step.step_id, code)
                    assert "？" in prompt and not re.search("答案是|应选[ABCD]|正确选项", prompt)
                    if len(right) > 1:
                        assert right not in prompt, (boss["boss_id"], kid, code, right, prompt)
                checked["wrong"] += 1
                if nested not in {parent, step.kc_id}:
                    checked["extra"] += 1
                    pairs.add((nested, code))
    assert checked == Counter(boss=n, wrong=wrong, extra=extra)
    assert len(pairs) == branches


@pytest.mark.parametrize(
    "subject,suffix,position,answer,topic,detail",
    [
        (J, "u04.boss03", 1, "60°", "折射角", "法线"),
        (J, "u06.boss04", 2, "采用不同质量单位书写", "释放位置", "水平面"),
        (J, "u07.boss05", 1, "水同时向两端流出", "水柱", "压强"),
        (J, "u08.boss03", 2, "一定等高", "阻力", "势能"),
        (J, "u09.boss05", 2, "25 ℃", "混合", "质量"),
        (J, "u10.boss08", 1, "12 Ω", "对折", "路径"),
        (J, "u11.boss07", 1, "120 J", "支路", "测量盒"),
        (J, "u12.boss06", 1, "0.020 Hz", "重复", "赫兹"),
        (H, "u05.boss08", 1, "4 m/s，向上", "滑块", "分量"),
        (H, "u06.boss07", 1, "12 V", "断开", "电阻"),
        (H, "u07.boss05", 1, "6 Ω", "直径", "面积"),
        (H, "u09.boss08", 2, "条纹间距再减半", "两束光", "间隔"),
        (H, "u10.boss02", 1, "0.40 N，0 N·m", "安培力", "力矩"),
        (H, "u12.boss02", 1, "0.83 倍", "滴数", "厚度"),
        (H, "u12.boss06", 2, "4.5 s，能", "位置记录", "时间间隔"),
        (H, "u13.boss05", 2, "能，因为光子能量超过第一激发能", "电离", "匹配"),
    ],
)
def test_transfer_question_at_embedded_member_uses_the_new_experiment(
    subject,
    suffix,
    position,
    answer,
    topic,
    detail,
):
    (boss,) = [r for r in records(subject, "boss") if r["boss_id"] == subject + "." + suffix]
    row = boss["spec"]
    raw = row["unseen_transfer"]
    spec = _normalize_raw_transfer_entry(raw, atlas_kc_id=row["sub_kc_id"], subject_id=subject)
    step = spec.steps[position - 1]
    assert spec.atlas_kc_id not in {step.kc_id, row["sub_kc_id"]}
    (code,) = [
        c
        for k, c in step.distractor_misconceptions.items()
        if (step.options or {}).get(k, k) == answer
    ]
    outcome = _grade(raw["steps"][position - 1], subject, answer)
    assert not outcome.is_correct and outcome.misconception_code == code
    question = _followup(spec.atlas_kc_id, step.step_id, code)
    assert topic in question and detail in question and not re.search(r"\d", question)


def _replay_error_for_lab(subject, suffix, mode, seed, step_number):
    """Submit a real distractor after any preceding correct steps."""
    registry = get_atlas_registry()
    source = subject + "." + suffix
    spec = None
    if "boss" in suffix:
        row = next(row for row in records(subject, "boss") if row["boss_id"] == source)
        raw = row["spec"]
        kid = raw["sub_kc_id"]
        spec = _materialize_variant_row_spec(kid, row, seed=seed, variant_index=0)
    else:
        raw = bank(subject)[source]
        kid = source
    if mode == "L2":
        spec = _normalize_raw_transfer_entry(
            raw["unseen_transfer"], atlas_kc_id=kid, subject_id=subject
        )
        assert spec
    runtime = StepScaffoldRuntime(registry=registry)
    view = runtime.start_session(
        atlas_kc_id=kid, mode=mode, seed=seed, language="zh", problem_spec=spec
    )
    sid = view["session_id"]
    problem = runtime._sessions[sid][1]
    for step in problem.steps[: step_number - 1]:
        result = runtime.submit_step(
            session_id=sid, step_id=step.step_id, answer=step.expected_answer, confidence="certain"
        )
        assert result["is_correct"]
    step = problem.steps[step_number - 1]
    code = "jp_ohm_local_mismatch" if subject == J else "hp_mag_circle_center_geom_err"
    key = next(k for k, c in step.distractor_misconceptions.items() if c == code)
    result = runtime.submit_step(
        session_id=sid,
        step_id=step.step_id,
        answer=(step.options or {}).get(key, key),
        confidence="certain",
        include_counterexample_preset=True,
    )
    assert not result["is_correct"] and not result["session_completed"]
    assert not result["verified_attempts_incremented"] and result["misconception_code"] == code
    preset = result["counterexample_preset"]
    assert preset and not preset["mutates_mastery"]
    page = view["visualizer_html"]
    assert len(page.encode()) <= 65536
    embedded = re.search(r'data-counterexample-presets="([^"]+)"', page)
    assert embedded and json.loads(html.unescape(embedded[1]))[code] == preset
    return page, preset["values"]


@pytest.mark.parametrize(
    "suffix,mode,seed,step_number,scene",
    [
        ("u10.t03.s1", "L1", 1, 2, "lorentz_helix"),
        ("u10.boss01", "L1", 0, 3, "ampere_force_rail"),
        ("u10.boss01", "L2", 0, 2, "ampere_force_rail"),
    ],
)
def test_magnetic_orbit_error_compares_a_quarter_circle_without_changing_the_experiment(
    suffix,
    mode,
    seed,
    step_number,
    scene,
):
    page, values = _replay_error_for_lab(H, suffix, mode, seed, step_number)
    assert 'data-lucern-geom="v1"' in page and 'data-param="R_m"' in page
    assert "h_phys.u10." + scene in page
    assert values == {"R_m": 2.6}
    for field in (-1, 0, 1):
        settings = (
            {"B": field, "th": 55}
            if scene == "lorentz_helix"
            else {"I_cur": -2, "B0": abs(field), "th": 355}
        )
        original, before = _scene(scene, **settings)
        assert before.pop("refdiam") is None and original.nodes["arc"].state == "undefined"
        for radius in (1.3, values["R_m"], 3.9):
            after, readout = _scene(scene, R_m=radius, **settings)
            assert readout.pop("refdiam") == pytest.approx(2 * radius)
            assert before == readout
            arc = after.nodes["arc"].extra["pts3d"]
            assert all(math.hypot(x, y) == pytest.approx(radius) and z == 0 for x, y, z in arc)
            chord = tuple(b - a for a, b in zip(arc[0], arc[-1], strict=True))
            assert math.hypot(*chord) == pytest.approx(math.sqrt(2) * radius)
            v, w = _vector(after, "cVA"), _vector(after, "cVB")

            def cosine(a, b):
                return (
                    sum(x * y for x, y in zip(a, b, strict=True)) / math.hypot(*a) / math.hypot(*b)
                )

            assert cosine(arc[0], v) == pytest.approx(0)
            assert cosine(arc[-1], w) == pytest.approx(0)
            assert cosine(v, w) == pytest.approx(0)
            assert cosine(chord, v) == pytest.approx(math.sqrt(0.5))
            assert cosine(chord, w) == pytest.approx(math.sqrt(0.5))


def test_local_voltage_preset_in_motor_and_joule_lab_drives_both_resistors_and_resets():
    """Run the shipped inline scripts in V8 with the web project's jsdom dependency."""
    import subprocess
    import sys

    cases = []
    for suffix, mode, number in (
        ("u11.t09.s1", "L1", 1),
        ("u11.t09.s1", "L2", 2),
        ("u11.t09.s2", "L1", 1),
        ("u11.t09.s2", "L2", 1),
        ("u11.boss07", "L2", 1),
        ("u11.boss09", "L1", 2),
        ("u11.boss09", "L2", 2),
    ):
        page, values = _replay_error_for_lab(J, suffix, mode, 0, number)
        assert 'data-kit-id="phys_j_em_motor_generator_v1"' in page
        assert values == {"r_rh": 15, "fault": "normal"}
        cases.append([page, values])
    english = render_visualizer_template("phys_j_em_motor_generator_v1", None, lang="en")
    cases.append([english, cases[0][1]])
    # A linked worktree can read dependencies from the checkout that owns the venv.
    web = [str(root / "web") for root in (ATLAS.parents[2], Path(sys.prefix).parent)]
    script = r"""
const fs=require('node:fs'), vm=require('node:vm'), assert=require('node:assert/strict')
const {web,cases}=JSON.parse(fs.readFileSync(0,'utf8'))
const {JSDOM,VirtualConsole}=require(require.resolve('jsdom',{paths:web}))
async function check(){
for(const [page,values] of cases){
    const errors=[], log=new VirtualConsole()
    log.on('jsdomError',e=>errors.push(e.message))
    const dom=new JSDOM(page,{runScripts:'outside-only',pretendToBeVisual:true,virtualConsole:log})
    const doc=dom.window.document, el=id=>doc.getElementById('pje-'+id)
    for(const item of doc.scripts){
        new vm.Script(item.textContent).runInContext(dom.getInternalVMContext(),{timeout:3000})
    }
    const active=()=>el('mode').querySelector('button[aria-pressed=true]').value
    const view=()=>[active(),el('rh').value,el('rh').disabled,
        ...['u0','ur','q0','qr','k1','k2','k3','k4'].map(id=>el(id).textContent),
        el('tap').getAttribute('d'),el('bar0').getAttribute('width')]
    const settle=()=>new Promise(resolve=>dom.window.setTimeout(resolve,0))
    await settle()
    const initial=view()
    dom.window.__lkSetParams(values)
    assert.equal(active(),'divider')
    assert.equal(el('rh').disabled,false)
    assert.equal(+el('rh').value,15)
    const num=id=>Number(el(id).textContent.match(/\d+\.\d+/)[0])
    for(const r of [15,0,1,10,20]){
        el('rh').value=r
        el('rh').dispatchEvent(new dom.window.Event('input',{bubbles:true}))
        const i=6/(10+r)
        const close=(a,b)=>assert.ok(Math.abs(a-b)<=.00051,[r,a,b].join(' '))
        close(num('k1'),i)
        close(num('u0'),10*i)
        close(num('ur'),6-10*i)
        close(num('q0'),100*i*i)
        close(num('qr'),10*r*i*i)
        close(num('k4'),i*i*(10+r))
        close(+el('bar0').getAttribute('width')/520,10/(10+r))
    }
    doc.querySelector('[data-go="reset"]').click()
    // The shared shell normalizes subscript glyphs into SVG tspans after a reset.
    await settle()
    assert.deepEqual(view(),initial)
    assert.deepEqual(errors,[])
    dom.window.close()
}
console.log(cases.length)
}
check().catch(err=>{console.error(err);process.exitCode=1})
"""
    result = subprocess.run(
        ["node", "-e", script],
        input=json.dumps({"web": web, "cases": cases}),
        capture_output=True,
        encoding="utf-8",
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert int(result.stdout) == len(cases)


def test_non_ohmic_winding_is_not_the_resistive_example():
    kid = "j_phys.u11.t09.s2"
    registry = get_atlas_registry()
    example = registry.get_sub_kc_bank_spec(kid, seed=0)
    first, second = example.steps
    # A running machine takes UI. Only the winding's I²r is Joule heat.
    total = 24 * 2 * 30
    heat = 2**2 * 1 * 30
    assert float(first.expected_answer) == total
    assert float(second.expected_answer) == total - heat
    spurious = 24**2 * 30 // 1
    assert (
        spurious > total
        and first.distractor_misconceptions[str(spurious)] == "jp_ohm_local_mismatch"
    )
    page, values = _replay_error_for_lab(J, "u11.t09.s2", "L1", 0, 1)
    assert "线圈" in page and "实际电流" in page and "并联" in page
    assert values["r_rh"] == 15 and str(spurious) not in page


def test_hall_carrier_and_voltage_errors_are_not_orbit_geometry():
    from deeptutor.services.practice.misconceptions import get_misconception_meta

    geom = "hp_mag_circle_center_geom_err"
    amount = Counter()
    for family, spec in enumerate(_senior_specs("u10.t05.s4")):
        for i, row, p in _cases(spec):
            if i < 0:
                # Reversing B, inferring n from a measured voltage, then a two-change comparison.
                expected = ((200, -200), (Fraction(1, 4000), 25 * 10**21), (12, 6))[family]
            else:
                n = Fraction(str(p["n_coeff"])) * 10**22
                charge = Fraction("1.6e-19")
                current = Fraction(str(p["I"]))
                thickness = Fraction(str(p["d_mm"])) / 1000
                field = Fraction(str(p["B"]))
                # With arbitrary fixed width, I=nqvwd and E_y=vB.
                width = Fraction(1, 50)
                drift = current / (n * charge * width * thickness)
                voltage = drift * field * width
                coefficient = voltage * thickness / (current * field)
                expected = (coefficient, voltage * 1000)
                rounded = {1: "0.000313", 2: "0.000156", Fraction(5, 2): "0.000125"}
                old = rounded[Fraction(str(p["n_coeff"]))]
                previous = _grade(row["steps"][0], H, old)
                assert (
                    not previous.is_correct and previous.misconception_code == "formula_misapplied"
                )
                amount["legacy"] += 1
            for index, (target, step) in enumerate(zip(expected, row["steps"], strict=True)):
                assert (
                    Fraction(_response(step)) == target
                    and _grade(step, H, _response(step)).is_correct
                )
                for ratio in (Fraction(1, 2), 2):
                    wrong = format(float(target * ratio), ".12g")
                    rejected = _grade(step, H, wrong)
                    assert not rejected.is_correct and rejected.misconception_code != geom
                    assert rejected.misconception_code == step["distractor_misconceptions"][wrong]
                    q = _followup(step["kc_id"], step["step_id"], rejected.misconception_code)
                    assert any(t in q for t in ("载流子", "厚度", "板面")) and "圆心" not in q
                    bridge = get_misconception_meta(rejected.misconception_code)["bridge_zh"]
                    assert not any(n in bridge for n in ("安培力", "圆心角", "弦切角"))
                    half_span = ratio == Fraction(1, 2) and (
                        (i >= 0 and index == 1) or (i < 0 and family in (0, 1) and index == 0)
                    )
                    unchanged_after_resize = (family, i, index, ratio) == (2, -1, 1, 2)
                    if half_span or unchanged_after_resize:
                        assert rejected.misconception_code == "hp_efield_u_ed_proj_err"
                        assert "投影" in bridge and "中线" in q
                        amount["projection"] += 1
                    amount["wrong"] += 1
    assert amount == {"legacy": 108, "wrong": 444, "projection": 111}
    twist = _senior_specs("u10.t05.s4")[2]["unseen_transfer"]
    (option,) = [o for o in twist["final_options"] if o["text"] == "12 mV"]
    assert option["misconception_code"] == "hp_efield_u_ed_proj_err"


@pytest.mark.parametrize(
    "family,step_number,value",
    [
        (0, 2, 6),
        (1, 1, 32),
        (1, 2, 16),
        (2, 2, 6),
        (2, 2, 24),
    ],
)
def test_transfer_orbit_diameter_errors_activate_geometry(family, step_number, value):
    spec = _senior_specs("u10.t03.s2")[family]
    raw = spec["unseen_transfer"]
    step = raw["steps"][step_number - 1]
    # Identical acceleration voltage gives m/q proportional to radius squared.
    # Doubling only the larger radius by mistake quadruples both inferred ratios.
    if family == 1:
        assert Fraction(_response(step)) * 4 == value
    else:
        assert Fraction(_response(step)) == 12 and value in (6, 24)
    result = _grade(step, H, str(value))
    assert not result.is_correct and result.misconception_code == "hp_mag_circle_center_geom_err"
    follow = _followup(step["kc_id"], step["step_id"], result.misconception_code)
    assert "直径" in follow and "半径" in follow
    k = spec["sub_kc_id"]
    normalized = _normalize_raw_transfer_entry(raw, atlas_kc_id=k, subject_id=H)
    page, _ = _render_step_visualizer(get_atlas_registry().get_kc(k), normalized)
    assert 'data-kit-id="phys_mag_boundary_circle_v1"' in page
    saved = re.search(r'data-counterexample-presets="([^"]+)"', page)
    assert saved and json.loads(html.unescape(saved[1]))[result.misconception_code]["values"] == {
        "R_m": 2.6
    }


def _check_field_distractor(step, text, code):
    from deeptutor.services.practice.misconceptions import get_misconception_meta

    question = _wrong_choice(step, text, code)
    # The shared bridge and the question appear together in the student card.
    intro = get_misconception_meta(code)["bridge_zh"]
    assert "安培力" not in intro and "安培力" not in question
    return question


def test_motional_emf_depends_on_signed_span_and_transverse_speed():
    bank_spec, context, _ = _senior_specs("u10.t09.s3")
    lengths = [Fraction(1), Fraction(1, 2), 0, 0, 2]
    labels = {Fraction(1): "BLv", Fraction(1, 2): "BLv/2", 2: "2BLv"}
    sign = "hp_vector_sign_unassigned"
    seen = 0
    for i, row, raw in _cases(bank_spec):
        if i < 0:
            continue
        # v is east, B points into the page. v cross B points north.
        # Equal voltage at the two ends is a consequence of zero net rise.
        span = lengths[i]
        stem = row["stem_zh_template"]
        step = row["steps"][-1]
        if span:
            expr = labels[span]
            assert _plain(_response(step)) == _plain(expr + "，向上端升势")
            hint = _check_field_distractor(step, expr + "，向下端升势", sign)
            assert "正方向" in hint
        else:
            assert "为零" == _response(step)
            if "圆环" in stem:
                # The two semicircles have opposite directed contributions.
                assert "同向" in raw["w2"]
            else:
                assert "水平金属棒" in stem and "磁力向右" in raw["w2"]
            hint = _check_field_distractor(step, raw["w2"], sign)
            assert "抵消" in hint
        assert _grade(step, H, _response(step)).is_correct
        seen += 1
    assert seen == 5
    got = []
    for i, row, raw in _cases(context):
        if i < 0:
            continue
        stem = row["stem_zh_template"]
        # Only the horizontal velocity crosses the inward field. When v is
        # parallel to B there is no initial separation at all.
        along_b = "场也向右" in stem
        vx = 3 * (-1 if "向左" in stem else 1)
        if "60°" in stem:
            vx = Fraction(vx, 2)
        field = 0 if along_b else Fraction(1, 2)
        voltage = field * vx * Fraction(2, 5)
        step = row["steps"][-1]
        assert _magnitude(_response(step), "V") == voltage
        hint = _check_field_distractor(step, raw["w2"], "formula_misapplied")
        assert "速度" in hint and "投影" in hint
        got.append(voltage)
    assert got == [Fraction(k, 10) for k in (6, -6, 0, 3, -3)]


def test_selector_and_analyzer_use_the_field_of_the_current_region():
    count = 0
    for row in _boss_cases(H, "u10.boss03"):
        e, b1, _, b2, q_over_m = _given_numbers(row)
        _, select, bend, _ = row["steps"]
        speed = e / b1
        # Substitute a field from the wrong side, once in each equation.
        for st, value, unit in [(select, e / b2, "m/s"), (bend, speed / (q_over_m * b1), "m")]:
            (choice,) = [v for v in st["options"].values() if _magnitude(v, unit) == value]
            q = _check_field_distractor(st, choice, "domain_boundary_omitted")
            assert "区" in q
            count += 1
    assert count == 10
    velocities = Counter()
    for row in _boss_cases(H, "u10.boss05"):
        turns, area, linkage, e, _ = _given_numbers(row)
        speed = e * turns * area / linkage
        step = row["steps"][1]
        assert _magnitude(_response(step), "m/s") == speed
        q = _check_field_distractor(step, "1200 m/s", "formula_misapplied")
        assert "平衡" in q and "选速" in q
        velocities[speed] += 1
    assert velocities == {n: 2 for n in (3000, 4000, 6000, 12000)}


def test_hall_sides_and_voltage_follow_electron_drift_across_both_field_directions():
    seen = set()
    for row in _boss_cases(H, "u10.boss06"):
        s = row["stem_zh_template"]
        up = "安培力向上" in s
        voltage = Fraction(int(re.search(r"绝对值为 (\d+) mV", s)[1]), 1000)
        density = 5 * 10**22
        charge = Fraction("1.6e-19")
        thickness = Fraction(1, 1000)
        current = Fraction(16, 100)
        width = Fraction(1, 200)
        drift = current / (density * charge * width * thickness)
        field = voltage / (drift * width)
        step = row["steps"][1]
        side, value = _response(step).split("，")
        # Electrons drift opposite to the stated current. Their negative sign
        # reverses the cross product. The side they reach has lower potential.
        assert side == ("上侧" if up else "下侧") and _magnitude(value, "T") == field
        (wrong,) = [
            v for v in step["options"].values() if _magnitude(v.split("，")[1], "T") == field / 10
        ]
        q = _check_field_distractor(step, wrong, "formula_misapplied")
        assert "电荷量" in q and "电势差" in q
        seen.add((side, field))
    assert seen == {(side, Fraction(n, 10)) for side in ("上侧", "下侧") for n in range(1, 5)}


@pytest.mark.parametrize(
    "suffix,index,input_text,code,word",
    [
        ("u10.boss05", 1, "1600 V/m", "formula_misapplied", "选速"),
        ("u10.boss06", 0, "6 mV", "formula_misapplied", "电场"),
        ("u10.boss10", 1, "0.8 m/s", "hp_dim_homogeneity_exp_err", "单位"),
    ],
)
def test_instrument_transfer_error_at_each_member(suffix, index, input_text, code, word):
    (boss,) = [x for x in records(H, "boss") if x["boss_id"] == H + "." + suffix]
    parent = boss["spec"]["sub_kc_id"]
    raw = boss["spec"]["unseen_transfer"]
    step = raw["steps"][index]
    _check_field_distractor(step, input_text, code)
    for kid in {step["kc_id"], parent, raw["atlas_kc_id"]}:
        assert word in _followup(kid, step["step_id"], code)


def test_equal_rod_velocities_do_not_make_each_motional_emf_vanish():
    spec = _senior_specs("u10.t13.s2")[2]["unseen_transfer"]
    one, loop = spec["steps"]
    assert Fraction(_response(one)) == Fraction(1, 2) * 4 * 1
    assert Fraction(_response(loop)) == 0
    result = _grade(one, H, "0")
    assert not result.is_correct and result.misconception_code == "domain_boundary_omitted"
    hint = _followup(one["kc_id"], one["step_id"], result.misconception_code)
    assert "单根" in hint and "闭合" in hint


def test_loaded_generator_zero_emf_option_has_no_high_terminal():
    n = 0
    for row in _boss_cases(H, "u10.boss10"):
        step = row["steps"][0]
        assert "右上端" in _response(step)
        (zero,) = [x for x in step["options"].values() if _magnitude(x.split("，")[1], "V") == 0]
        assert zero == "两端等势，0 V"
        q = _check_field_distractor(step, zero, "domain_boundary_omitted")
        assert "有效长度" in q
        n += 1
    assert n == 8


@pytest.mark.parametrize("subject,hard,soft", [(J, 16, 3), (H, 33, 7)])
def test_subject_bridge_text_distinguishes_all_destinations(subject, hard, soft):
    from deeptutor.learning.atlas.bridge_resolver import check_bridge_topology

    reg = get_atlas_registry()
    edges = []
    for node in reg.iter_subject_kcs(subject):
        source = node.atlas_kc_id
        seen = {}
        expected = {
            (target, kind)
            for items, kind in [
                (node.prerequisite_ids, "hard_prereq"),
                (node.soft_reference_ids, "soft_reference"),
            ]
            for target in items
            if not target.startswith(subject + ".")
        }
        for link in node.cross_subject_bridges:
            target = reg.get_kc(link.target_kc_id)
            assert target.subject_id == link.target_subject != subject
            assert link.source_kc_id == source and link.status == "resolved_v2"
            # ThreeColPrerequisiteTree groups buttons by these two labels.
            label = (reg.get_subject_or_none(target.subject_id).name_zh, link.concept_zh.strip())
            assert label[1] and label not in seen, (source, label, seen, link.target_kc_id)
            seen[label] = (link.target_kc_id, link.relation)
            edges.append(link)
        assert set(seen.values()) == expected, source
    assert Counter(x.relation for x in edges) == {"hard_prereq": hard, "soft_reference": soft}
    assert check_bridge_topology(edges, registry=reg)["ok"]


def _relation(src, dst):
    kc = get_atlas_registry().get_kc(src)
    (item,) = [x for x in kc.cross_subject_bridges if x.target_kc_id == dst]
    return item.concept_zh


def test_motion_bridges_separate_average_speed_from_mean_velocity():
    # Walk 30 m out in 6 s and 30 m back in 10 s.
    lengths = (30, 30)
    times = (6, 10)
    speed = Fraction(sum(lengths), sum(times))
    velocity = Fraction(lengths[0] - lengths[1], sum(times))
    assert velocity == 0 and speed == Fraction(15, 4)
    assert speed != (Fraction(30, 6) + Fraction(30, 10)) / 2
    text = _relation(H + ".u01.t02.s1", J + ".u01.t05.s2")
    assert re.search("平均速度.{0,3}位移.{0,4}总时间", text)
    assert re.search("平均速率.{0,3}总路程.{0,4}总时间", text)
    diagram = _relation(J + ".u01.t04.s2", "j_math.u04.t06.s2")
    assert "斜率" in diagram and "面积" in diagram
    junior = _relation(J + ".u01.t05.s2", "j_math.u01.t07.s2")
    assert "总路程" in junior and "总时间" in junior


def test_force_bridges_separate_inertia_work_rate_and_lever_arms():
    lever = _relation(J + ".u08.t07.s2", "j_math.u01.t11.s2")
    arm = _relation(J + ".u08.t05.s2", "j_math.u14.t01.s2")
    assert "平衡" in lever and "效率" not in lever
    assert "垂直" in arm and "作用线" in arm
    mass = _relation(H + ".u03.t01.s1", J + ".u06.t07.s2")
    assert "惯性不变" in mass
    power = _relation(H + ".u05.t02.s1", J + ".u08.t02.s2")
    assert "快慢" in power and "平均" in power and "瞬时" in power
    # A nonzero force perpendicular to the instantaneous velocity has zero power.
    assert sum(f * v for f, v in zip((0, 10), (3, 0), strict=True)) == 0
    rate = _relation(H + ".u10.t08.s2", J + ".u12.t05.s1")
    assert "磁通量变化" in rate and "阻碍" in rate


@pytest.mark.parametrize("subject", SUBJECTS)
def test_kc_titles_agree_in_the_bank_cards_and_primary_figures(subject):
    reg = get_atlas_registry()
    titles = {kc.atlas_kc_id: kc.name_zh for kc in reg.iter_subject_kcs(subject)}
    assert titles == {key: r["name_zh"] for key, r in bank(subject).items()}
    assert titles == {r["sub_kc_id"]: r["name_zh"] for r in records(subject, "feynman")}
    for r in records(subject, "diagrams_v2"):
        if r["source"] == "banks_main":
            assert r["name_zh"] == titles[r["sub_kc_id"]]
    if subject == H:
        for row in records(H, "variants"):
            assert row["spec"]["name_zh"] == titles[row["sub_kc_id"]]


def test_beaker_mass_intercept_and_density_slope_have_different_units():
    entry = bank(J)[J + ".u05.t04.s2"]
    assert "质量" in entry["name_zh"] and "自重" not in entry["name_zh"]
    cases = 0
    for i, row, p in _cases(entry):
        if i < 0:
            continue
        intercept, volume, total = (Fraction(str(p[k])) for k in ("m_cup", "V_cm3", "m_tot"))
        assert 0 < intercept < total and volume > 0
        mass, density = row["steps"]
        rho = Fraction(_response(density))
        assert mass["unit_suffix"] == "g" and density["unit_suffix"] == "kg/m^3"
        assert Fraction(_response(mass)) == total - intercept
        # Check the line in grams and cubic centimetres via the SI slope.
        assert intercept + rho * volume / 1000 == total
        assert total / volume != rho / 1000
        cases += 1
    assert cases == 33


@pytest.mark.parametrize("index,accel_over_g", [(0, 0), (1, Fraction(1, 2)), (2, Fraction(-1, 2))])
def test_static_friction_on_a_lift_tracks_acceleration_not_velocity(index, accel_over_g):
    u = _senior_specs("u02.t04.s2")[index]["unseen_transfer"]
    assert ("匀速下降", "向上加速", "向下加速")[index] in u["stem_zh"]
    assert "相对工装" in u["stem_zh"]
    # Choose an admissible signed acceleration in each of the three ranges.
    weight = 10
    friction = weight * (1 + accel_over_g)
    step = u["steps"][-1]
    label = (
        "等于10 N" if friction == weight else "大于10 N" if friction > weight else "小于10 N且为正"
    )
    assert _response(step) == label and u["why_zh"] == step["why_zh"]
    assert "向上为正" in step["why_zh"] and "向上加速度" not in step["why_zh"]
    assert step["why_zh"] in step["hints"][2]["prompt_zh"]
    for candidate in step["options"].values():
        assert _grade(step, H, candidate).is_correct == (candidate == label)


def test_damper_travel_closes_both_kinematic_and_energy_balances():
    seen = Counter()
    for family, spec in enumerate(_senior_specs("u08.t07.s2")):
        for i, r, _ in _cases(spec):
            if i < 0:
                continue
            m, v, M, force = _given_numbers(r)
            # Accelerations and time to a common speed from the two free bodies.
            end = v / (force / m + force / M)
            common = v - force * end / m
            assert common == force * end / M and m * v == (m + M) * common
            d0 = (v + common) * end / 2
            d1 = common * end / 2
            travel = d0 - d1
            loss = (m * v * v - (m + M) * common * common) / 2
            assert 0 < travel < d0 and force * travel == loss
            speed, displacement = r["steps"]
            for step, value in ((speed, common), (displacement, travel)):
                assert math.isclose(float(_response(step)), float(value), rel_tol=5e-6)
                assert _grade(step, H, _response(step)).is_correct
            if family == 1:
                assert "缓冲器" in r["stem_zh_template"]
                assert "压缩量" in displacement["prompt_zh"]
                assert "压缩量" in displacement["why_zh"] and "动能" in displacement["why_zh"]
                assert "嵌入" not in spec["name_zh"]
            seen[family] += 1
    assert seen == {0: 36, 1: 36, 2: 36}


def _check_conversion_step(subject, step, unit, other_unit, multiplier):
    assert step["answer_type"] == "numeric" and step["unit_suffix"] == unit
    value = _response(step)
    other = f"{Decimal(value) * Decimal(multiplier):f} {other_unit}"
    assert _grade(step, subject, value).is_correct
    assert _grade(step, subject, f"{value} {unit}").is_correct
    # Check that the comparator actually recognizes the same measurement
    # before testing the instructional requirement for a particular unit.
    assert physics.verify_physics_answer(f"{value} {unit}", other, subject_id=subject).passed
    result = _grade(step, subject, other)
    assert not result.is_correct and step["enforce_target_unit"], (
        step["prompt_zh"],
        value,
        other,
        result,
    )
    return _followup(step["kc_id"], step["step_id"], result.misconception_code)


@pytest.mark.parametrize(
    "suffix,step,unit,other,multiplier,n",
    [
        ("u01.t01.s3", 2, "s", "ms", "1000", 144),
        ("u01.t08.s2", 1, "m/s", "km/h", "3.6", 27),
        ("u05.t01.s2", 2, "kg", "g", "1000", 16),
        ("u05.t03.s2", 1, "g/cm^3", "kg/m^3", "1000", 12),
        ("u05.t03.s3", 1, "g/cm^3", "kg/m^3", "1000", 20),
        ("u05.t05.s2", 1, "g/cm^3", "kg/m^3", "1000", 20),
        ("u11.t01.s1", 1, "kWh", "J", "3600000", 8),
    ],
)
def test_junior_conversion_outputs_require_the_requested_unit(
    suffix, step, unit, other, multiplier, n
):
    total = 0
    for row, _ in _bank_cases(J, suffix):
        text = _check_conversion_step(J, row["steps"][step - 1], unit, other, multiplier)
        assert re.search("分钟|车速|克|质量|体积|小时", text)
        total += 1
    assert total == n


@pytest.mark.parametrize("family", [0, 1, 2])
def test_vernier_both_unit_fields_require_the_requested_scale(family):
    total = 0
    for index, row, p in _cases(_senior_specs("u07.t02.s2")[family]):
        if index < 0 and family != 2:
            # No conversion task. For the zero correction and scale readings,
            # equivalent physical lengths remain acceptable.
            if family == 0:
                raw = Decimal(16) + 13 * Decimal("0.02")
                pair = (raw, raw - Decimal("0.04"))
            else:
                resolution = 1 - Decimal(19) / 20
                pair = (resolution, 15 + 7 * resolution)
            for step, v in zip(row["steps"], pair, strict=True):
                assert Decimal(_response(step)) == v
                assert _grade(step, H, f"{v / 10:f} cm").is_correct
                assert not _grade(step, H, f"{v:f} cm").is_correct
            total += 1
            continue
        mm, cm = row["steps"]
        if index < 0:
            actual = Decimal("2.34") - Decimal("-0.02")
        else:
            actual = Decimal(str(p["L0"])) + Decimal(str(p["n"])) * Decimal("0.02")
        assert Decimal(_response(mm)) == actual and Decimal(_response(cm)) * 10 == actual
        assert len(_response(mm).split(".")[1]) == 2 and len(_response(cm).split(".")[1]) == 3
        for step, unit, other, multiplier in ((mm, "mm", "cm", "0.1"), (cm, "cm", "mm", "10")):
            text = _check_conversion_step(H, step, unit, other, multiplier)
            assert "毫米" in text and "厘米" in text
            assert not _grade(step, H, _response(step) + "0").is_correct
        total += 1
    assert total == 25


def test_orbit_speed_conversion_distinguishes_target_from_general_speed():
    t = _senior_specs("u04.t10.s1")[2]["unseen_transfer"]
    velocity, acceleration = t["steps"]
    assert _response(velocity) == "8000"
    assert (
        Decimal(_response(velocity)) ** 2 / Decimal(6400000)
        == Decimal(_response(acceleration))
        == 10
    )
    text = _check_conversion_step(H, velocity, "m/s", "km/s", "0.001")
    assert "单位" in text and "半径" in text
    # Ordinary speed calculations still accept a correct scaled quantity.
    seen = 0
    for row, _ in _senior_rows("u04.t10.s1"):
        step = row["steps"][1]
        km = Decimal(_response(step)) / 1000
        assert _grade(step, H, f"{km:f} km/s").is_correct
        assert not _grade(step, H, f"{km:f} m/s").is_correct
        seen += 1
    assert seen


def test_isobaric_interval_step_has_kelvin_target_without_offset():
    transfer = bank(H)[H + ".u12.t05.s2"]["unseen_transfer"]
    delta, volume = transfer["steps"]
    assert delta["quantity_kind"] == "temp_diff" and delta["unit_suffix"] == "K"
    assert delta["enforce_target_unit"]
    assert _grade(delta, H, "20").is_correct and _grade(delta, H, "20 K").is_correct
    assert not _grade(delta, H, "293.15 K").is_correct
    assert not _grade(delta, H, "20 J").is_correct
    assert math.isclose(float(_response(volume)), 2 * (1 + 20 / 293.15), rel_tol=1e-10)


def _edition_location(subject, edition, suffix):
    kid = f"{subject}.{suffix}"
    loc = locate_sub_kc_in_edition(subject, kid, edition)
    assert loc and loc["edition_id"] == edition and kid.rsplit(".", 1)[0] in loc["topic_ids"]
    assert loc["section_title_zh"] in loc["coordinate_label_zh"]
    return loc


def test_suke_revised_grade_eight_light_and_matter_links():
    def loc(suffix):
        return _edition_location(J, "suke_2024", suffix)

    ray = loc("u04.t05.s1")
    lens = loc("u04.t07.s1")
    assert "第三章" in ray["section_title_zh"] and "折射" in ray["section_title_zh"]
    assert "第三章" in lens["chapter_title_zh"]
    assert "折射" in lens["chapter_title_zh"] and "透镜" in lens["chapter_title_zh"]
    assert ray["position_index"] < lens["position_index"]
    # The later composite topics also include internal energy or circuits.
    # Point back to the introduction in G8B without moving all this material.
    for suffix, intro in [("u09.t01.s1", "分子"), ("u10.t01.s1", "静电")]:
        where = loc(suffix)
        assert "九年级上" in where["volume_title_zh"]
        assert intro in where["section_title_zh"]
        assert re.search(r"八(?:年级)?下.*第十章", where["section_title_zh"])


def test_suke_revised_electricity_communication_and_energy():
    coords = [
        _edition_location(J, "suke_2024", suffix)
        for suffix in (
            "u11.t08.s1",
            "u11.t11.s1",
            "u12.t01.s1",
            "u12.t05.s1",
            "u12.t06.s1",
            "u12.t07.s1",
        )
    ]
    assert {loc["volume_title_zh"] for loc in coords} == {"九年级下册"}
    assert all(a["position_index"] < b["position_index"] for a, b in zip(coords, coords[1:]))
    for item in coords[:2]:
        assert re.search("第十五章.*电功和电热", item["chapter_title_zh"])
    for item in coords[2:4]:
        assert re.search("第十六.*电和磁", item["chapter_title_zh"])
        assert "电磁转换" not in item["chapter_title_zh"]
    assert "第十七章" in coords[-2]["section_title_zh"] and "通信" in coords[-2]["section_title_zh"]
    assert "第十八章" in coords[-1]["section_title_zh"] and "能源" in coords[-1]["section_title_zh"]


# The publisher's order can put a laboratory observation before the model
# used in a combined problem.  Keep the two paths distinct.  The reading
# cue must name what to review for the actual problem, not just say “later”.
@pytest.mark.parametrize(
    "edition,task,dependency,model,review",
    [
        ("pep_2024", "u11.t11.s2", "u11.t10.s3", "故障", "家庭电路"),
        ("suke_2024", "u02.t01.s3", "u01.t03.s2", "时差", "第五章"),
        ("suke_2024", "u02.t05.s3", "u01.t08.s1", "行车", "第五章"),
        ("suke_2024", "u02.t05.s4", "u01.t05.s1", "双脉冲", "第五章"),
        ("suke_2024", "u04.t01.s3", "u01.t03.s2", "测距", "第五章"),
        ("suke_2024", "u04.t04.s3", "u04.t03.s1", "光路", "反射"),
        ("suke_2024", "u06.t09.s2", "u06.t07.s3", "静摩擦", "二力平衡"),
    ],
)
def test_junior_edition_combined_problems(edition, task, dependency, model, review):
    assert J + "." + dependency in get_atlas_registry().get_kc(J + "." + task).prerequisite_ids
    earlier = _edition_location(J, edition, task)
    later = _edition_location(J, edition, dependency)
    assert earlier["position_index"] < later["position_index"]
    title = earlier["section_title_zh"]
    assert model in title and review in title and ("先学" in title or "学完" in title)


@pytest.mark.parametrize("edition", ["luke_2019", "huke_2019"])
def test_senior_edition_combined_problems(edition):
    # A ring sliding towards the vertical under a fixed pulley and two
    # spheres fixed to a pivoted rod require different kinematic relations.
    registry = get_atlas_registry()
    for task, dependency, model, chapter in [
        ("u05.t04.s4", "u04.t08.s2", "竖直圆周", "第3章"),
        ("u05.t07.s1", "u04.t01.s4", "速度投影", "第2章"),
        ("u05.t07.s2", "u04.t04.s2", "定轴转动", "第3章"),
    ]:
        assert H + "." + dependency in registry.get_kc(H + "." + task).prerequisite_ids
        early = _edition_location(H, edition, task)
        later = _edition_location(H, edition, dependency)
        assert early["volume_id"] == later["volume_id"]
        assert early["position_index"] < later["position_index"]
        assert chapter in later["chapter_title_zh"]
        label = early["section_title_zh"]
        if task.startswith("u05.t07."):
            # The two prerequisites share one section. Tie each chapter
            # number directly to its model, including the order.
            assert label.startswith("先修·")
            pairs = label.removeprefix("先修·").split()
            assert len(pairs) == 2
            index = {"u05.t07.s1": 0, "u05.t07.s2": 1}[task]
            assert pairs[index] == chapter.removeprefix("第") + model
        else:
            assert re.search(model + "[^，。]*" + chapter, label)
    photon = _edition_location(H, edition, "u13.t05.s4")
    metal = _edition_location(H, edition, "u13.t02.s1")
    assert photon["position_index"] < metal["position_index"]
    assert "光电效应" in photon["section_title_zh"] and "光电效应" in metal["section_title_zh"]


# In the 320 px edition panel, the label has 183 CSS px at 13 px per
# ideograph. Check the meaning of the leading text. This estimate cannot
# replace measuring the rendered glyphs and links in Chrome.
def _leading_label(title, cue):
    span = title.partition(cue)
    assert span[1], (title, cue)
    # In these headings the digits and section numbers use proportional
    # Latin type. Count them approximately, not as full ideographs.
    return sum(1 if c.isascii() or c in "·§–" else 2 for c in span[0] + span[1]) <= 28


def _edition_topic_label(subject, edition, topic):
    suffix = f"u{topic[:2]}.t{topic[2:]}.s1"
    return _edition_location(subject, edition, suffix)["section_title_zh"]


@pytest.mark.parametrize("edition", ["pep_2024", "huke_2024", "suke_2024"])
def test_junior_mobile_edition_evaporation(edition):
    name = get_atlas_registry().get_kc(J + ".u03.t04.s1").name_zh
    assert all(c in name for c in ("温度", "面积", "空气流动", "湿度"))
    title = _edition_topic_label(J, edition, "0304")
    assert "蒸发" in title and "吸热" in title
    assert not re.search(r"(?:三|3)(?:大|个)?因素", title) or re.search(
        "湿度(?:相同|不变|一定)", title
    )


@pytest.mark.parametrize("edition", ["pep_2024", "huke_2024", "suke_2024"])
def test_junior_mobile_edition_level_and_activity_cues(edition):
    for cue, topics in [
        ("拓展", "0104 0107 0108 0410 0507 0611 0712 0806 0811 0905 1012 1106"),
        ("跨学科实践", "0206 0308 0412 0706 0713 0808 0908 1008 1101 1110 1204"),
        ("实验", "0106 0505 0506 0605 0610 0704 0807 0903 1004 1006 1009 1105 1108 1202"),
    ]:
        for topic in topics.split():
            title = _edition_topic_label(J, edition, topic)
            assert _leading_label(title, cue), (edition, topic, title)


def test_junior_mobile_edition_reading_order():
    for edition, topic, need in [
        ("pep_2024", "1111", "家庭电路"),
        ("suke_2024", "0201", "第五章"),
        ("suke_2024", "0205", "第五章"),
        ("suke_2024", "0401", "第五章"),
        ("suke_2024", "0404", "反射"),
        ("suke_2024", "0609", "二力平衡"),
        ("suke_2024", "0901", "第十章"),
        ("suke_2024", "1001", "第十章"),
    ]:
        title = _edition_topic_label(J, edition, topic)
        assert _leading_label(title, need), (edition, topic, title)


@pytest.mark.parametrize("edition", ["pep_2019", "huke_2019", "luke_2019"])
def test_senior_mobile_edition_scope(edition):
    # PEP distinguishes extension-only tasks from mixed sections. Topic
    # 07.12 is explicitly a mixed section in the Shanghai edition only.
    mixed = "0104 0108 0202 0401 0403 0404 0408 0411 0502 0601 0602 0607 0703 0709 0802 0806 0808 0903 0908 0911 1001 1005 1009 1102 1105 1303 1304"
    extensions = (
        "0106 0209 0210 0308 0309 0310 0412 0606 0610 0711 0807 0905 1004 1006 1013 1103 1206"
    )
    for topic in (mixed + " " + extensions).split() + (
        {"pep_2019": ["0507"], "huke_2019": ["0712"]}.get(edition, [])
    ):
        title = _edition_topic_label(H, edition, topic)
        cue = "拓展" if edition == "pep_2019" else "含拓展"
        assert _leading_label(title, cue), (edition, topic, title)
        if edition == "pep_2019" and topic in mixed.split():
            assert "与拓展" in title or "含拓展" in title
    for topic in "0107 0109 0110 0208 0307 0407 0410 0508 0509 0704 1010 1012 1205 1302".split():
        title = _edition_topic_label(H, edition, topic)
        assert _leading_label(title, "综合"), (edition, topic, title)


@pytest.mark.parametrize("edition", ["luke_2019", "huke_2019"])
def test_senior_mobile_edition_reading_order(edition):
    for topic, cue in [
        ("0504", "第3章"),
        ("0507", "速度投影"),
        ("0507", "定轴转动"),
        ("1305", "光电效应"),
    ]:
        title = _edition_topic_label(H, edition, topic)
        assert _leading_label(title, cue), (edition, topic, title)


def _navigation_name(subject, code):
    key = f"{subject}.u{code[:2]}.t{code[2:4]}.s{code[4:]}"
    return get_atlas_registry().get_kc(key).name_zh


@pytest.mark.parametrize(
    "subject, codes",
    [
        (J, "01032 04082 05012 05032 06042 07122 08093 08111 09061 10032 11011 12062"),
        (H, "02083 03032 05021 05042 06042 07031 07112 08012 08052 08062 09081 10012 10031 11072"),
    ],
)
def test_physics_navigation_titles_avoid_unbreakable_equations(subject, codes):
    # These labels intersected the learn button in the edition list. A
    # short symbol is harmless. A whole equation can be wider than the
    # remaining column. Recheck actual layout separately with the browser.
    for code in codes.split():
        title = _navigation_name(subject, code)
        assert not re.search(r"\$[^$]{4,}\$", title), (code, title)


@pytest.mark.parametrize(
    "code,concept,spoiler",
    [
        ("02012", "传播", "真空不能"),
        ("02042", "信息", "探伤"),
        ("03021", "熔化", "熔化吸热"),
        ("03052", "沸腾", "吸热温度不变"),
        ("03073", "干冰", "先升华"),
        ("04072", "凹透镜", "平行过焦"),
        ("04102", "遮挡", "完整但变暗"),
        ("04121", "显微镜", "物镜投影仪"),
        ("05062", "挂壁", "偏大"),
        ("06034", "测力计", "示数仍为"),
        ("07042", "压强", "同深各向相等"),
        ("07111", "排水量", "吃水变浅"),
        ("07122", "浮冰", "下降|不变|上升"),
        ("07132", "密度计", "细吸管"),
        ("08091", "动滑轮", "省半力"),
        ("09032", "比热容", "升温慢者"),
        ("09061", "汽油机", "机→内|内→机"),
        ("10032", "电流表", "0[.]02"),
        ("10052", "电压表", "0[.]5"),
        ("10053", "误串联", "灯不亮"),
        ("10112", "多次测量", "禁止求平均"),
        ("11071", "电热器", "小为高温挡"),
        ("12041", "通电导体", "同反"),
        ("12053", "感应电流", "同反"),
    ],
)
def test_junior_navigation_identifies_the_task_without_giving_the_conclusion(
    code, concept, spoiler
):
    title = _navigation_name(J, code)
    assert concept in title and not re.search(spoiler, title), title


def test_ice_transfer_has_three_distinct_displacement_calculations():
    row = bank(J)[J + ".u07.t12.s2"]
    title = _navigation_name(J, "07122")
    assert "夹物" in title and "盐水" in title
    # Constant density, no overflow or evaporation. Terms are in grams
    # and cubic centimetres. Floating wood continues to displace its mass
    # of water, a stone now displaces its own smaller volume.
    ice, load, water, wood, rock = 180, 12, Fraction(1), Fraction(3, 5), Fraction(3)
    assert wood < water < rock
    pure = ice / water
    before = (ice + load) / water
    assert pure + load / water == before
    assert pure + load / rock < before
    assert pure > ice / Fraction(5, 4)
    first, last = row["unseen_transfer"]["steps"]
    assert "不变" in _response(first) and "下降" in _response(last)


def test_household_fault_selection_keeps_open_short_and_underdetermined_cases():
    kid = J + ".u11.t11.s2"
    title = _navigation_name(J, "11112")
    assert "故障" in title and "保护" in title and "中性线断路" not in title
    source = bank(J)[kid]
    observed = set()
    for i, row, params in _cases(source):
        if i < 0:
            assert "完好" in _response(row["steps"][0])
            assert "乙断路" in _response(row["steps"][1])
            continue
        stem = row["stem_zh_template"]
        assert "仿真" in stem and "专业人员" in stem
        if "两孔相对地均接近火线电位" in stem:
            rule, reason, topics, keys = (
                "进户零线断路",
                "几乎没有电压",
                ("对地", "灯灭"),
                ("按顺序相减", "不能"),
            )
        elif "开关进线端为火线电位" in stem:
            rule, reason, topics, keys = "开关处断路", "开关两端", ("导线", "触点"), ("相同", "零")
        elif "校验灯" in stem:
            rule, reason, topics, keys = (
                "被短路",
                "承担全部电压",
                ("串联", "节点|连通"),
                ("相等", "当作同一节点"),
            )
        else:
            assert "双极开关" in stem and "保护动作" in stem
            rule, reason, topics, keys = (
                "不足以细分",
                "隔离",
                ("双极", "电位"),
                ("两组", "保持不变"),
            )
        assert reason in _response(row["steps"][0])
        assert rule in _response(row["steps"][1])
        observed.add(rule)
        for step, topic, key in zip(row["steps"], topics, keys, strict=True):
            clue, question, worked = step["hints"]
            assert re.search(topic, question["prompt_zh"])
            assert question["sub_expected"] == key
            assert len(set(question["sub_options"])) == 2 and key in question["sub_options"]
            answer = _response(step)
            assert answer in worked["prompt_zh"]
            for prompt in (clue, question):
                assert not any(t in prompt["prompt_zh"] for t in (answer, rule, "{help"))
    assert len(observed) == 4


@pytest.mark.parametrize(
    "code,concept,spoiler",
    [
        ("01023", "速率", "仍可加速"),
        ("01092", "路程", "有向面积求总位移、路程"),
        ("02102", "平衡", "垂直条件"),
        ("03093", "传送带", "再反向加速"),
        ("04083", "支持力", "失重|超重"),
        ("06042", "电势能", "高电势低势能"),
        ("07031", "改装", "串联分压"),
        ("07112", "电桥", "R_1 R_4"),
        ("08011", "动量", "动量的矢量性"),
        ("09041", "质点", "在平衡位置附近振动"),
        ("10022", "功率", "功率为零"),
        ("10082", "电动势", "阻碍磁通量变化"),
    ],
)
def test_senior_navigation_identifies_the_task_without_giving_the_conclusion(
    code, concept, spoiler
):
    title = _navigation_name(H, code)
    assert concept in title and not re.search(spoiler, title), title


def test_signed_emf_and_current_direction_are_both_reached_under_lenz():
    kid = H + ".u10.t08.s2"
    label = _navigation_name(H, "10082")
    assert all(term in label for term in ("磁通量", "楞次", "电动势"))
    lesson = bank(H)[kid]["steps"][1]["hints"][1]
    assert all(term in lesson["prompt_zh"] for term in ("闭合", "向里", "减小"))
    assert lesson["sub_expected"] == "顺时针"
    # Normal towards reader, positive winding CCW. Flux per turn in Wb.
    variants = [row["spec"] for row in records(H, "variants") if row["sub_kc_id"] == kid]
    (signed,) = [
        v["unseen_transfer"] for v in variants if "向外为正法线" in v["unseen_transfer"]["stem_zh"]
    ]
    flux, emf = signed["steps"]
    change = Fraction(1, 10) * (Fraction(1, 5) - Fraction(-1, 5))
    value = -20 * change / Fraction(2, 5)
    assert value == -2
    for step, correct in [(flux, change), (emf, value)]:
        assert _grade(step, H, str(float(correct))).is_correct
        assert not _grade(step, H, str(float(-correct))).is_correct


@pytest.mark.parametrize("edition", ["huke_2019", "luke_2019", "pep_2019"])
def test_mobile_edition_section_references_keep_both_links(edition):
    if edition == "pep_2019":
        first = _edition_location(H, edition, "u10.t07.s1")
        assert first["volume_id"] == "selective_2"
        assert first["chapter_id"] == "ch02" and first["section_id"] == "s01"
        title = first["section_title_zh"]
        assert title == "2.1-2.2磁通量·必修三13.2-13.3"
    else:
        first = _edition_location(H, edition, "u05.t07.s1")
        assert first["volume_id"] == "compulsory_2"
        assert first["chapter_id"] == ("ch03" if edition == "huke_2019" else "ch01")
        assert first["section_id"] == "s07"
        title = first["section_title_zh"]
        assert title == "先修·2章速度投影 3章定轴转动"
    # These three sections have just three KCs and each KC must carry
    # both cross-references in the real edition locator.
    for num in [2, 3]:
        suffix = ("u10.t07.s" if edition == "pep_2019" else "u05.t07.s") + str(num)
        assert _edition_location(H, edition, suffix)["section_title_zh"] == title


# With a 183 CSS px column, the previous long prefix left the last
# character at the ellipsis boundary on 42 sections in three editions.
# Pin the chapter reference, scope and model independently of internal
# chapter IDs. The Shanghai and Shandong chapter numbers can differ.
@pytest.mark.parametrize(
    "topic,shandong,shanghai,model",
    [
        ("0104", 2, 2, "小车测速与逐差法"),
        ("0202", 3, 3, "胡克定律与弹簧组"),
        ("0209", 4, 3, "绳、杆与滑轮约束"),
        ("0309", 5, 4, "传送带与相对滑程"),
        ("0310", 5, 4, "叠放物块滑动临界"),
        ("0401", 2, 2, "分运动与绳杆约束"),
        ("0601", 1, 1, "电荷守恒与库仑力"),
        ("0602", 1, 2, "场强叠加与对称性"),
        ("0703", 3, 3, "串并联与电表改装"),
        ("0709", 4, 4, "电源输出与电容器"),
        ("0903", 2, 2, "单摆与重力加速度"),
        ("0911", 5, 4, "干涉、衍射与偏振"),
        ("1001", 1, 1, "安培力与有效长度"),
        ("1004", 1, 1, "有界磁场首次出界"),
        ("1013", 2, 2, "双杆与电容器电路"),
        ("1103", 3, 3, "非正弦波的有效值"),
        ("1105", 3, 3, "理想变压器的功率"),
        ("1206", 1, 2, "充放气与活塞联动"),
        ("1302", 6, 6, "光电效应与遏止电压"),
        ("1304", 4, 5, "粒子散射与原子核"),
    ],
)
def test_senior_compact_chapter_coordinates(topic, shandong, shanghai, model):
    for edition, chapter in [("luke_2019", shandong), ("huke_2019", shanghai)]:
        title = _edition_topic_label(H, edition, topic)
        scope = "综合" if topic == "1302" else "含拓展"
        assert title == f"{chapter}章 {scope} · {model}", (edition, topic, title)


def test_senior_compact_chapter_flux():
    assert _edition_topic_label(H, "huke_2019", "0712") == "5章 含拓展 · 磁通量与电磁感应"


def test_senior_compact_chapter_energy():
    # These are two discrete links, not the entire interval 8.2–8.4.
    assert _edition_topic_label(H, "pep_2019", "0503") == "§8.2、8.4 重力势能与弹性势能"


@pytest.mark.parametrize(
    "subject,n,editions",
    [
        (
            J,
            380,
            {
                "pep_2024": ("人民教育出版社", 3),
                "huke_2024": ("上海科学技术出版社", 2),
                "suke_2024": ("江苏凤凰科学技术出版社", 4),
            },
        ),
        (
            H,
            435,
            {
                "pep_2019": ("人民教育出版社", 6),
                "huke_2019": ("上海科技教育出版社", 6),
                "luke_2019": ("山东科学技术出版社", 6),
            },
        ),
    ],
)
def test_curriculum_bindings_and_edition_maps(subject, n, editions):
    kcs = [
        kc
        for f in sorted((ATLAS / "subjects" / subject / "units").glob("*.json"))
        for kc in json.loads(f.read_text(encoding="utf-8"))["sub_kcs"]
    ]
    ids = {k["sub_kc_id"] for k in kcs}
    assert ids == set(bank(subject)) and len(ids) == len(kcs) == n
    registry = get_atlas_registry()
    graph = {}
    for kc in kcs:
        kid = kc["sub_kc_id"]
        assert kid.startswith(kc["topic_id"] + ".") and kc["topic_id"].startswith(
            kc["unit_id"] + "."
        )
        assert kc["subject_id"] == subject
        for ref in kc["prerequisite_ids"] + kc["soft_reference_ids"]:
            target = registry.get_kc(ref)
            assert target
            if ref in ids and ref in kc["prerequisite_ids"]:
                assert target.semester_order <= kc["semester_order"]
        assert all(registry.get_kc_or_alias(legacy) for legacy in kc["legacy_v1_kc_ids"])
        graph[kid] = ids.intersection(kc["prerequisite_ids"])
        vb = _binding(kid)
        assert vb == kc["verifier_binding"] and vb["plugin"] == "physics"
        assert vb["checker"] in physics.PHYSICS_CHECKER_NAMES
        primary = bank(subject)[kid].get("verifier_checker") or vb["checker"]
        assert primary in physics.PHYSICS_CHECKER_NAMES
        assert kc["visualizer_binding"]["template_id"]
    assert set(TopologicalSorter(graph).static_order()) == ids
    for edition, (publisher, num) in editions.items():
        f = ATLAS / "edition_views" / subject / f"{edition}.json"
        view = json.loads(f.read_text(encoding="utf-8"))
        assert view["subject_id"] == subject and view["edition_id"] == edition
        assert view["publisher_zh"] == publisher and len(view["volumes"]) == num
        mapped = []
        for volume in view["volumes"]:
            for chapter in volume["chapters"]:
                for section in chapter["sections"]:
                    topics = set(section["topic_ids"])
                    for kid in section["sub_kc_ids"]:
                        assert bank(subject)[kid]["topic_id"] in topics, (edition, kid, topics)
                        location = locate_sub_kc_in_edition(subject, kid, edition)
                        assert location and location["volume_id"] == volume["volume_id"]
                        assert location["chapter_id"] == chapter["chapter_id"]
                        assert location["section_id"] == section["section_id"]
                        mapped.append(kid)
        assert set(project_sub_kc_order(subject, edition)) == ids
        assert Counter(mapped) == Counter(ids), edition


def test_variant_families_and_unseen_entries():
    variants = records(H, "variants")
    keys = {(r["sub_kc_id"], r["variant_family"]) for r in variants}
    assert len(keys) == len(variants)
    assert Counter(family for _, family in keys) == {
        "context_transfer": 431,
        "conceptual_trap_exam_twist": 428,
    }
    missing = set(bank(H)) - {kid for kid, _ in keys}
    assert missing == {"h_phys.u02.t01.s3", "h_phys.u12.t02.s2"}
    for row in variants:
        kid = row["sub_kc_id"]
        assert row["spec"]["sub_kc_id"] == kid and row["craft_pattern_id"]
        assert row in tutor.get_variant_specs(kid)
    for kid in missing:
        assert len(list(_cases(bank(H)[kid]))) > 2
        assert bank(H)[kid]["unseen_transfer"]["steps"]
    assert all(not tutor.get_variant_specs(k) for k in bank(J))


@pytest.mark.parametrize("subject,n", [(J, 95), (H, 115)])
def test_boss_fusion_and_answer_distribution(subject, n):
    bosses = records(subject, "boss")
    assert len({b["boss_id"] for b in bosses}) == len(bosses) == n
    prompts = Counter()
    keys = Counter()
    for boss in bosses:
        steps = boss["spec"]["steps"]
        fused = set(boss["fused_sub_kc_ids"])
        assert 3 <= len(fused) == len(steps) <= 4
        assert {step["kc_id"] for step in steps} == fused <= set(bank(subject))
        assert boss["spec"]["unseen_transfer"]["steps"]
        prompts[_plain(steps[0]["prompt_zh"])] += 1
        keys[steps[2]["expected_answer"]] += 1
    assert max(prompts.values()) <= 2
    assert set(keys) == set("ABCD") and max(keys.values()) / n <= 0.45


@pytest.mark.parametrize("subject", SUBJECTS)
def test_feynman_cards_and_both_tree_indices(subject):
    ids = set(bank(subject))
    for section in ("feynman", "trees"):
        assert Counter(r["sub_kc_id"] for r in records(subject, section)) == Counter(ids)
    for kid in ids:
        card = tutor.get_feynman_card(kid)
        tree = tutor.get_tutor_tree(kid)
        assert card and tree and card["sub_kc_id"] == tree["sub_kc_id"] == kid
        explanations = {
            _plain(card[field])
            for field in ("intuition_30s_zh", "why_invent_zh", "boundary_counterexample_zh")
        }
        assert len(explanations) == 3 and all(explanations)
        for branch, index, key in (
            ("step_branches", "step_branch_index", "step_id"),
            ("misconception_socratic_branches", "misconception_index", "code"),
        ):
            assert len(tree[branch]) == len(tree[index]) > 0
            assert {b[key]: b for b in tree[branch]} == tree[index]
        for sid, row in tree["step_branch_index"].items():
            assert tutor.get_step_branch(kid, sid) == row
            assert row["why_this_step_zh"] and row["everyday_analogy_zh"]
        for code, row in tree["misconception_index"].items():
            assert tutor.get_misconception_branch(kid, code) == row
            assert row["socratic_zh"].strip()
        pitfalls = card["top3_pitfalls_zh"]
        assert len(pitfalls) == 3 and all(
            p["tip_zh"] and p["code"] in tree["misconception_index"] for p in pitfalls
        )


@pytest.mark.parametrize("subject,covered,total", [(J, 312, 656), (H, 357, 810)])
def test_source_retrieval_order_and_pointer_identity(subject, covered, total):
    """检查指针完整性和检索顺序。原文相关性需另查原书。"""
    by_kid = {}
    identity = {}
    for r in records(subject, "source_slices"):
        assert r["sub_kc_id"] in bank(subject) and r["subject_id"] == subject
        by_kid.setdefault(r["sub_kc_id"], []).append(r)
        token = (r["book_id"], r["book_title"], r["page_num"])
        assert r["chunk_id"] and all(token) and r["page_num"] > 0
        assert identity.setdefault(r["chunk_id"], token) == token
    assert len(by_kid) == covered and sum(map(len, by_kid.values())) == total
    for kid in bank(subject):
        refs = tutor.get_source_slice_refs(kid)
        assert refs == by_kid.get(kid, [])
        assert [row["rank"] for row in refs] == list(range(1, len(refs) + 1))
        scores = [row["cosine_bge_m3"] for row in refs]
        assert scores == sorted(scores, reverse=True)


@pytest.mark.parametrize("subject,topics,frames,checks", [(J, 116, 464, 393), (H, 128, 511, 442)])
def test_board_sequence_and_quick_check_fields(subject, topics, frames, checks):
    boards = records(subject, "whiteboard_frames")
    assert len(boards) == len({b["topic_id"] for b in boards}) == topics
    assert Counter(k for b in boards for k in b["sub_kc_ids"]) == Counter(bank(subject).keys())
    assert sum(len(b["frames"]) for b in boards) == frames
    actual = 0
    for board in boards:
        ordered = board["frames"]
        assert [f["frame_index"] for f in ordered] == list(range(1, len(ordered) + 1))
        assert board["formula_anatomy_card"]["top_trap"]["counterexample_zh"].strip()
        if board["topic_id"] == "h_phys.u10.t05":
            assert len(ordered) == 3 and len(board["sub_kc_ids"]) == 4
        for kid in board["sub_kc_ids"]:
            assert tutor.get_whiteboard_frames(kid) == board
        for frame in ordered:
            assert frame["board_markdown_zh"].strip() and frame["spoken_narration_zh"].strip()
            if quick := frame.get("quick_check"):
                actual += 1
                assert quick["question_zh"] and str(quick["expected_answer_canonical"]).strip()
                assert quick["gentle_nudge_zh"] and quick["praise_zh"]
    assert actual == checks


@pytest.mark.parametrize("subject,npack,ninline", [(J, 177, 32), (H, 169, 100)])
def test_svg_digest_reference_and_rendered_markup(subject, npack, ninline):
    def check(row):
        xml = tutor.instantiate_diagram_v2_svg(row, params=row.get("sample_params_0") or {})
        assert xml == row["diagram_svg"]
        assert tutor.validate_diagram_v2_visual_quality(xml)[0]
        root = ET.fromstring(xml)
        assert root.attrib["viewBox"] == "0 0 480 286" and root.attrib["aria-label"]
        assert not re.search(r"<script|javascript:|on\w+=|\b(?:NaN|Infinity)\b", xml, re.I)

    images = records(subject, "diagrams_v2")
    assert len({r["target_id"] for r in images}) == len(images) == npack
    boss = {r["boss_id"] for r in records(subject, "boss")}
    for image in images:
        assert image["sub_kc_id"] in bank(subject)
        if image["source"] == "banks_main":
            assert image["problem_id"] == bank(subject)[image["sub_kc_id"]]["problem_id"]
        else:
            assert image["problem_id"] in boss
        payload = image["diagram_svg"].encode("utf-8")
        assert len(payload) == image["svg_bytes"]
        assert hashlib.sha256(payload).hexdigest() == image["svg_sha256"]
        check(image)
    inline = [r for _, _, r in _specs(subject) if r.get("diagram_svg")]
    assert len(inline) == ninline
    for row in inline:
        check(row)


SCENE_NAMES = (
    "lorentz_helix",
    "lorentz_no_work",
    "ampere_force_rail",
    "cyclotron_spiral",
    "hall_effect_3d",
    "em_flux_coil_3d",
    "faraday_rod_cut",
    "coupled_double_rod",
)


def test_spatial_scene_identifiers():
    docs = records(H, "scenes_v1")
    assert {x["scene_id"] for x in docs} == {f"h_phys.u10.{k}" for k in SCENE_NAMES}
    assert len(docs) == len(SCENE_NAMES)
    for doc in docs:
        assert not validate_geom_scene(doc)
        assert get_geom_scene(doc["scene_id"]) == doc


def _scene(name, **params):
    doc = get_geom_scene(f"h_phys.u10.{name}")
    solved = solve_scene(doc, overrides=params)
    assert all(solved.raw_params[k] == v for k, v in params.items())
    result = {}
    for line in solved.readouts:
        value = line.get("value")
        if line["state"] == "undefined":
            assert value is None and line["text"] == "—"
        else:
            assert line["state"] == "ok" and math.isfinite(value)
        result[line["id"].removeprefix("r_")] = value
    return solved, result


def _vector(scene, name):
    ends = scene.nodes[name].extra
    return tuple(b - a for a, b in zip(ends["a3"], ends["b3"], strict=True))


@pytest.mark.parametrize("field", [-1, 0, 1])
def test_lorentz_velocity_is_perpendicular_to_force_and_charge_reverses_it(field):
    vectors = []
    for negative in (True, False):
        scene, r = _scene("lorentz_no_work", B=field, neg=negative, time=0, phi=0)
        v = _vector(scene, "vv")
        assert r["pwr"] == 0 and r["f"] == pytest.approx(abs(field) * math.hypot(*v))
        assert r["ang"] == (90 if field else None)
        if field:
            f = _vector(scene, "vf")
            assert sum(a * b for a, b in zip(v, f, strict=True)) == pytest.approx(0)
            assert f[0] * field * (-1 if negative else 1) > 0
            vectors.append(f)
        else:
            # No arrow or angle can be assigned to a zero force.
            assert scene.nodes["vf"].state == "undefined" and not scene.nodes["vf"].extra
    if field:
        assert vectors[0] == pytest.approx(tuple(-x for x in vectors[1]))


@pytest.mark.parametrize("field", [-1, 0, 1])
def test_helix_and_cyclotron_zero_field_and_pitch(field):
    for angle in (0, 60, 90, 180):
        _, r = _scene("lorentz_helix", B=field, th=angle, v0=2)
        transverse = 2 * math.sin(math.radians(angle))
        assert r["force"] == pytest.approx(abs(field) * transverse)
        if field and angle not in (0, 180):
            assert r["period"] == pytest.approx(2 * math.pi / abs(field))
            assert r["rad"] == pytest.approx(transverse / abs(field))
            assert r["pitch"] == pytest.approx(abs(2 * math.cos(math.radians(angle)) * r["period"]))
        else:
            assert r["rad"] is r["period"] is r["pitch"] is None
    for share in (5, 100):
        _, r = _scene("cyclotron_spiral", B=field, share=share, phi=90, R_m=2)
        if field:
            assert r["radius"] == pytest.approx(2 * math.sqrt(share / 100))
            assert r["t"] * r["f"] == pytest.approx(0.25)
            assert r["speed"] ** 2 / 2 == pytest.approx(r["ekm"] * share / 100000)
        else:
            assert all(v is None for v in r.values())


@pytest.mark.parametrize("angle", [0, 90, 180, 270, 360])
def test_rail_direction_signed_flux_and_projected_area(angle):
    theta = math.radians(angle)
    for current in (-2, 0, 2):
        _, rail = _scene("ampere_force_rail", I_cur=current, B0=1, th=angle, t=0.5)
        transverse = -current * 1.2 * math.sin(theta)
        assert rail["fy"] == pytest.approx(transverse)
        assert rail["f"] == pytest.approx(abs(transverse))
        assert rail["y"] == pytest.approx(1000 * transverse * 0.5**2 / 2)
    for field in (-1, 0, 1):
        _, coil = _scene("em_flux_coil_3d", B0=field, th=angle)
        assert coil["area"] == pytest.approx(abs(math.cos(theta)))
        assert coil["phi"] == pytest.approx(field * math.cos(theta))
        assert coil["change"] == pytest.approx(coil["phi"] - field)


@pytest.mark.parametrize("field", [-1, 0, 1])
def test_hall_sign_and_integral_of_motional_emf(field):
    for fluid in (False, True):
        for negative in (False, True):
            for drive in (-1, 0, 1):
                _, hall = _scene(
                    "hall_effect_3d", B0=field, drive=drive, neg=negative, fluid=fluid, n=25
                )
                q = (-1 if negative else 1) * 1.6e-19
                v = drive if fluid else drive / (25e22 * q * 0.001 * 0.02)
                assert hall["v"] == pytest.approx(v)
                assert hall["e"] == pytest.approx(1000 * field * v)
                assert hall["uh"] == pytest.approx(0.02 * hall["e"])
    for speed in (-2, 0, 2):
        _, straight = _scene("faraday_rod_cut", B0=field, th=90, u=speed, spin=False)
        _, spin = _scene("faraday_rod_cut", B0=field, th=90, u=speed, spin=True)
        assert straight["emf"] == pytest.approx(speed * field)
        assert spin["emf"] == pytest.approx(-speed * field / 2)
        assert spin["end"] == pytest.approx(-2 * spin["emf"])


@pytest.mark.parametrize("held", [True, False])
def test_coupled_rod_momentum_energy_and_polarity(held):
    u = 0.25
    for time in (0, 1, 2):
        for field in (-1, 0, 1):
            _, out = _scene("coupled_double_rod", B0=field, u=u, t=time, one=held)
            v1, v2 = out["v1"], out["v2"]
            assert out["m"] == pytest.approx(v1 + v2)
            assert 2 * out["i"] == pytest.approx(-field * (v2 - v1))
            assert out["gap"] > 0 and out["q"] >= -1e-12
            if held:
                assert v1 == 0
                work = out["gap"] - (3.5 - 1)  # 1 N pulls the moving rod.
            else:
                assert v1 + v2 == pytest.approx(u)
                assert v2 - v1 == pytest.approx(u * math.exp(-(field**2) * time))
                work = 0
            assert (v1**2 + v2**2 - u**2) / 2 + out["q"] == pytest.approx(work)


@pytest.mark.parametrize("subject,old,new", [(J, 42, 45), (H, 46, 47)])
def test_old_and_new_templates_bilingual_main_and_transfer(subject, old, new):
    entries = {k: fn for k, fn in KC_TEMPLATE_REGISTRY.items() if k.startswith(subject + ".")}
    assert Counter(k.split(".")[1][0] for k in entries) == {"m": old, "u": new}
    for kid, generate in entries.items():
        for seed in range(20):
            main = generate(random.Random(seed), unseen=False)
            transfer = generate(random.Random(seed), unseen=True)
            assert _plain(main.stem_zh) != _plain(transfer.stem_zh), (kid, seed)
            for unseen, item in ((False, main), (True, transfer)):
                assert len(item.steps_zh) == 3 and all(item.steps_zh), (kid, seed)
                assert all(code in MISCONCEPTION_TAXONOMY for _, _, code in item.distractors)
                for lang in ("zh", "en"):
                    rendered = render_checkpoint_mcq(
                        random.Random(seed),
                        kc_id=kid,
                        kc_name=kid,
                        spec=item,
                        unseen_transfer=unseen,
                        zh=lang == "zh",
                    )
                    texts = list(rendered["options"].values())
                    expected = rendered["options"][rendered["expected_answer"]]
                    assert len(texts) == 4 and rendered["explanation"]
                    assert _plain(expected) == _plain(getattr(item, "correct_" + lang)), (
                        kid,
                        seed,
                        lang,
                    )
                    _choice_set(texts, (kid, seed, lang))
                    assert not detect_option_spoiler_leak(texts, texts.index(expected), lang=lang)


@pytest.mark.parametrize("subject", SUBJECTS)
def test_real_placement_and_shared_fallback_twenty_seeds(subject):
    registry = get_atlas_registry()
    for kid, spec in bank(subject).items():
        meta = {
            "misconception_codes": registry.get_kc(kid).misconception_codes,
            "atlas_kc_id": kid,
            "unit_id": spec["unit_id"],
        }
        for seed in range(20):
            fallback = _generate_from_declarative_bank(kid, subject, seed, meta)
            diag = registry.render_diagnostic_item("diag." + kid, seed=seed)
            assert fallback and fallback["zh"] and fallback["correct"], (kid, seed)
            assert len(diag.options) == 4
            _choice_set(list(diag.options.values()), (kid, seed))
            if kid not in KC_TEMPLATE_REGISTRY:
                assert fallback["zh"] == diag.prompt_zh
                assert fallback["correct"] == diag.options[diag.correct_answer]
                # A repeated distractor tag is silently replaced during the shuffle.
                # Compare by displayed text even after the answer letters have moved.
                rendered = {diag.options[x]: c for x, c in diag.distractor_misconceptions.items()}
                assert len(rendered) == 3 and rendered == dict(fallback["distractors"]), (kid, seed)
            for key, text in diag.options.items():
                target = key == diag.correct_answer
                code = "" if target else diag.distractor_misconceptions[key]
                for answer in (key, text):
                    assert _grade_placement_response(diag, answer) == (target, code), (
                        kid,
                        seed,
                        answer,
                    )
                if not target:
                    assert _followup(kid, "s1", code)


class _RecordedChoices(random.Random):
    """只记录真实随机选择所经的分支，保留普通种子的可复现性。"""

    def __init__(self, seed):
        super().__init__(seed)
        self.route = []

    def choice(self, seq):
        index = super().choice(range(len(seq)))
        self.route.append((len(seq), index))
        return seq[index]


def _reachable_examples(generate, unseen):
    # Branch lengths may depend on earlier choices. Every newly discovered
    # prefix adds all its possible child indices to the pending set.
    pending = {()}
    widths = {}
    for seed in range(40000):
        rng = _RecordedChoices(seed)
        item = generate(rng, unseen=unseen)
        path = ()
        for width, index in rng.route:
            if path not in widths:
                widths[path] = width
                pending.discard(path)
                pending.update(path + (j,) for j in range(width))
            assert widths[path] == width, (generate.__name__, path)
            path += (index,)
        if path in pending:
            pending.remove(path)
            assert item == generate(random.Random(seed), unseen=unseen)
            yield seed, item
        if not pending:
            return
    pytest.fail(f"{generate.__name__} unseen={unseen} still missing {len(pending)} branches")


_INLINE_MATH = re.compile(r"(?<!\\)(\$\$?)(.+?)(?<!\\)\1|\\\((.+?)\\\)|\\\[(.+?)\\\]", re.S)
_LOOSE_MATH = re.compile(r"(?<!\\)\$|\\(?:[a-zA-Z]+|[()[\]])")


def _check_math_delimiters(text, tag):
    outside = _INLINE_MATH.sub(" ", text)
    assert not _LOOSE_MATH.search(outside), (tag, text)


@pytest.mark.parametrize("subject,minimum", [(J, 1014), (H, 1464)])
def test_every_diagnostic_branch_including_tuple_fields(subject, minimum):
    """遍历分支并检查公式边界。严格渲染由真实 Node KaTeX 另行验证。"""
    count = 0
    for kid, generate in KC_TEMPLATE_REGISTRY.items():
        if not kid.startswith(subject + "."):
            continue
        for unseen in (False, True):
            for seed, item in _reachable_examples(generate, unseen):
                tag = (kid, unseen, seed)
                count += 1
                assert len(item.steps_zh) == len(set(item.steps_zh)) == 3, tag
                assert len(item.distractors) == 3, tag
                for field in (
                    item.stem_zh,
                    item.stem_en,
                    item.correct_zh,
                    item.correct_en,
                    item.explanation_zh,
                    item.explanation_en,
                    *item.steps_zh,
                    *(text for zh, en, _ in item.distractors for text in (zh, en)),
                ):
                    assert field, tag
                    _check_math_delimiters(field, tag)
                for step in item.steps_zh[:2]:
                    assert _plain(item.correct_zh) not in _plain(step), (tag, step, item.correct_zh)
    assert count >= minimum


@pytest.mark.parametrize("seed,peak", [(0, 311), (1, 220)])
def test_ac_cycle_square_and_signed_net_charge(seed, peak):
    item = KC_TEMPLATE_REGISTRY["h_phys.u11.t02.s1"](random.Random(seed), unseen=False)
    assert f"{peak} V" in item.stem_zh
    square = Fraction(peak**2, 2)
    value = (
        str(square.numerator)
        if square.denominator == 1
        else rf"\frac{{{square.numerator}}}{{{square.denominator}}}"
    )
    for line in (item.correct_zh, item.steps_zh[2]):
        _check_math_delimiters(line, (seed, peak))
        assert value + r"\text{ V}^2" in line and "有向平均电流" in line


@pytest.mark.parametrize(
    "seed,medium,trend", [(1, "纯水", "不变"), (0, "盐水", "上升"), (5, "石块", "下降")]
)
def test_floating_ice_displaced_volume_after_melting(seed, medium, trend):
    item = KC_TEMPLATE_REGISTRY["j_phys.u07.t12.s2"](random.Random(seed), unseen=False)
    assert medium in item.stem_zh
    assert "液面" + trend in item.correct_zh and "液面" + trend in item.steps_zh[-1]
    # Masses in g, volumes in cm³. Ice is initially afloat. The submerged
    # stone no longer displaces its own weight of water after melting.
    stone = 6 if medium == "石块" else 0
    density = Fraction(6, 5) if medium == "盐水" else Fraction(1)
    before = (120 + stone) / density
    after = 120 + Fraction(stone, 3)
    assert ("不变" if before == after else "上升" if after > before else "下降") == trend
    if not stone:
        assert not any("石块" in t or "杂质" in t for t in item.steps_zh)


@pytest.mark.parametrize(
    "kid,seed",
    [
        ("j_phys.u01.t01.s2", 0),
        ("j_phys.u07.t12.s2", 1),
        ("h_phys.u01.t01.s2", 0),
        ("h_phys.u07.t02.s3", 2),
    ],
)
def test_reveal_cannot_count_as_independent_mastery(kid, seed):
    runtime = StepScaffoldRuntime(registry=get_atlas_registry())
    view = runtime.start_session(
        atlas_kc_id=kid, mode="L1", seed=seed, session_id="before-" + kid, language="zh"
    )
    sid = "after-" + kid
    independent = runtime.start_session(
        atlas_kc_id=kid, mode="L2", seed=seed, session_id=sid, language="zh"
    )
    assert not independent["can_use_hints"] and independent["unseen"]
    assert _plain(view["stem_zh"]) != _plain(independent["stem_zh"])
    spec = runtime._sessions[sid][1]
    demo = runtime.reveal_worked_example(sid, reason="compare_method")
    assert not demo["mutates_verified_mastered"] and not demo["mutates_fsrs"]
    assert _plain(demo["final_answer_markdown"]) == _plain(spec.final_answer)
    for step, worked in zip(spec.steps, demo["worked_example_steps"], strict=True):
        md = worked["derivation_markdown"]
        _check_math_delimiters(md, (kid, step.step_id))
        shown = (
            step.options[step.expected_answer]
            if step.answer_type == "choice"
            else step.expected_answer
        )
        assert _plain(shown) in _plain(md)
        result = runtime.submit_step(
            session_id=sid, step_id=step.step_id, answer=step.expected_answer, confidence="certain"
        )
        assert result["is_correct"]
    assert result["session_completed"] and not result["independent_pass"]


@pytest.mark.parametrize(
    "kid,bad_diag,diag_right,wrong,code,practice,transfer",
    [
        ("j_phys.u04.t08.s2", "A", "D", "D", "domain_boundary_omitted", ["B", "D"], ["A", "B"]),
        (
            "j_phys.u07.t13.s2",
            "A",
            "B",
            "A",
            "jp_hydrometer_scale_dir_err",
            ["C", "12.5 cm", "A"],
            ["4 cm^3", "10 cm", "A"],
        ),
        (
            "j_phys.u10.t12.s1",
            "B",
            "A",
            "1.2",
            "jp_ohm_local_mismatch",
            ["0.72", "10.8"],
            ["B", "C"],
        ),
        (
            "j_phys.u03.t01.s2",
            "A",
            "B",
            "12",
            "jp_thermo_below_zero_read",
            ["-12", "3"],
            ["C", "D"],
        ),
        (
            "h_phys.u01.t01.s2",
            "A",
            "C",
            "30",
            "hp_disp_vs_dist_scalar_err",
            ["110", "30"],
            ["1200", "0"],
        ),
        (
            "h_phys.u07.t02.s3",
            "A",
            "B",
            "A",
            "hp_micrometer_half_mm_miss",
            ["C", "8.650"],
            ["3.734", "3.722"],
        ),
        (
            "h_phys.u12.t02.s2",
            "A",
            "D",
            "B",
            "hp_brownian_thermal_motion_err",
            ["D", "A"],
            ["C", "A"],
        ),
        (
            "h_phys.u09.t07.s2",
            "A",
            "C",
            "B",
            "hp_optics_medium_ray_geom_err",
            ["D", "B"],
            ["B", "C"],
        ),
    ],
)
def test_student_diagnosis_error_scaffold_correction_and_independent_transfer(
    kid, bad_diag, diag_right, wrong, code, practice, transfer
):
    registry = get_atlas_registry()
    diagnostic = registry.render_diagnostic_item("diag." + kid, seed=0)
    rejected, diagnosis = _grade_placement_response(diagnostic, bad_diag)
    assert rejected is False and _followup(kid, "s1", diagnosis)
    assert _grade_placement_response(diagnostic, diag_right) == (True, "")
    subject = kid.split(".")[0]
    ut = _normalize_raw_transfer_entry(
        bank(subject)[kid]["unseen_transfer"], atlas_kc_id=kid, subject_id=subject
    )
    assert ut
    rt = StepScaffoldRuntime(registry=registry)
    for mode, spec, answers in (("L1", None, practice), ("L2", ut, transfer)):
        sid = f"physics-{kid}-{mode}"
        view = rt.start_session(
            atlas_kc_id=kid, mode=mode, language="zh", seed=0, session_id=sid, problem_spec=spec
        )
        assert len(view["steps"]) == len(answers)
        for v in view["steps"]:
            assert not any(
                v.get(k) for k in ("action_zh", "why_zh", "worked_answer", "expected_answer")
            )
        for i, (step, answer) in enumerate(zip(view["steps"], answers, strict=True)):
            link = dict(session_id=sid, step_id=step["step_id"])
            if mode == "L2":
                with pytest.raises(HintForbiddenInIndependentModeError):
                    rt.request_hint(**link, level=1)
            elif i == 0:
                attempt = rt.submit_step(**link, answer=wrong)
                assert not attempt["is_correct"] and attempt["misconception_code"] == code
                assert _followup(kid, step["step_id"], code)
                first = rt.request_hint(**link, level=1)
                second = rt.request_hint(**link, level=2)
                assert first["prompt_zh"] != second["prompt_zh"]
                for tip in (first, second):
                    assert tip["prompt_zh"] and not tip["worked_step"] and not tip["why_zh"]
                scaffold = rt._sessions[sid][1].steps[i].hints[1]
                bad = next(
                    (v for v in scaffold.sub_options if v != scaffold.sub_expected), "-999.991"
                )
                for value, ok in [(bad, False), (scaffold.sub_expected, True)]:
                    result = rt.request_hint(**link, level=2, sub_answer=value)
                    assert result["sub_answer_correct"] is ok
            result = rt.submit_step(**link, answer=answer, confidence="certain")
            assert result["is_correct"], (kid, mode, i, answer)
        assert result["session_completed"]
        assert result["independent_pass"] is (mode == "L2")


def test_automatic_variant_selection_and_micrometer_precision():
    kid = "h_phys.u07.t02.s3"
    variants = tutor.get_variant_specs(kid)
    assert len(variants) == 2
    for i, row in enumerate(variants):
        seed = i + 1
        wanted = _materialize_variant_row_spec(kid, row, seed=seed, variant_index=i)
        assert wanted is not None
        rt = StepScaffoldRuntime(registry=get_atlas_registry())
        sid = f"phys-micrometer-{i}"
        rt.start_session(atlas_kc_id=kid, mode="L1", seed=seed, language="zh", session_id=sid)
        actual = rt._sessions[sid][1]
        assert actual.stem_zh == wanted.stem_zh and "螺旋测微器" in actual.stem_zh
        for step in actual.steps:
            response = rt.submit_step(
                session_id=sid, step_id=step.step_id, answer=step.expected_answer
            )
            assert response["is_correct"]
        assert response["session_completed"]


def test_si_bases_and_compound_dimensions():
    bases = ("kg", "m", "s", "A", "K", "mol", "cd")
    for i, unit in enumerate(bases):
        meta = physics.parse_quantity_with_unit_meta("1 " + unit)
        assert meta["dim"] == tuple(int(i == j) for j in range(7))
        assert meta["scale"] == 1
    for unit, dimension, scale in [
        ("km/h", (0, 1, -1, 0, 0, 0, 0), Fraction(5, 18)),
        ("mm²", (0, 2, 0, 0, 0, 0, 0), Fraction("1e-6")),
        ("mL", (0, 3, 0, 0, 0, 0, 0), Fraction("1e-6")),
        ("g/cm³", (1, -3, 0, 0, 0, 0, 0), 1000),
        ("kPa", (1, -1, -2, 0, 0, 0, 0), 1000),
        ("N·s", (1, 1, -1, 0, 0, 0, 0), 1),
        ("J/(kg·K)", (0, 2, -2, 0, -1, 0, 0), 1),
        ("kWh", (1, 2, -2, 0, 0, 0, 0), 3600000),
        ("mW", (1, 2, -3, 0, 0, 0, 0), Fraction("0.001")),
        ("MW", (1, 2, -3, 0, 0, 0, 0), 1000000),
        ("mV", (1, 2, -3, -1, 0, 0, 0), Fraction("0.001")),
        ("kΩ", (1, 2, -3, -2, 0, 0, 0), 1000),
        ("μF", (-1, -2, 4, 2, 0, 0, 0), Fraction("1e-6")),
        ("N/C", (1, 1, -3, -1, 0, 0, 0), 1),
        ("Wb", (1, 2, -2, -1, 0, 0, 0), 1),
        ("T", (1, 0, -2, -1, 0, 0, 0), 1),
        ("MeV", (1, 2, -2, 0, 0, 0, 0), Fraction("1.602176634e-13")),
    ]:
        actual = physics.parse_quantity_with_unit_meta("1 " + unit)
        assert actual and actual["dim"] == dimension and actual["scale"] == scale, (unit, actual)


@pytest.mark.parametrize("subject", SUBJECTS)
@pytest.mark.parametrize(
    "question,expected,equivalent,wrong",
    [
        ("力", "12 N", "12000 mN", "12 kg"),
        ("速度", "10 m/s", "36 km/h", "10 m"),
        ("速度变化量", "-6 m/s", "-21.6 km/h", "6 m/s"),
        ("功率", "1 mW", "0.001 W", "1 MW"),
        ("面积", "1 cm²", "0.0001 m²", "0.01 m²"),
        ("体积", "1 cm³", "1 mL", "0.001 m³"),
        ("温度", "20 ℃", "293.15 K", "20 K"),
        ("功", "3 J", "3 N·m", "3 W"),
        ("电能", "1 kWh", "3.6e6 J", "1 kW"),
    ],
)
def test_answer_and_single_step_agree_on_sign_units_and_dimensions(
    subject, question, expected, equivalent, wrong
):
    for value, correct in ((expected, True), (equivalent, True), (wrong, False)):
        result = physics.verify_physics_answer(
            expected, value, subject_id=subject, question=question
        )
        steps = physics.verify_physics_steps(
            [value], expected_answer=expected, subject_id=subject, question=question
        )
        assert result.passed is correct and steps and steps["all_valid"] is correct, (
            value,
            result,
            steps,
        )


@pytest.mark.parametrize("subject", SUBJECTS)
def test_temperature_intervals_and_unit_suffix_semantics(subject):
    for question, kind, good, bad in [
        ("初温", "temp_point", "293.15 K", "20 K"),
        ("温升", "temp_diff", "20 K", "293.15 K"),
    ]:
        for value, correct in ((good, True), (bad, False)):
            result = physics.verify_physics_answer(
                "20 ℃", value, quantity_kind=kind, subject_id=subject, question=question
            )
            assert result.passed is correct
    for suffix in ("m/s", None):
        for answer, ok in (
            ("10", bool(suffix)),
            ("10 m/s", True),
            ("36 km/h", False),
            ("-10 m/s", False),
        ):
            result = physics.verify_physics_answer(
                "10 m/s",
                answer,
                subject_id=subject,
                question="速度必须用米每秒表示",
                unit_suffix=suffix,
                enforce_target_unit=True,
            )
            assert result.passed is ok, (suffix, answer, result)


@pytest.mark.parametrize("subject,ntemplates,nspatial", [(J, 14, 0), (H, 14, 16)])
def test_all_lab_bindings_select_real_templates_in_both_languages(subject, ntemplates, nspatial):
    registry = get_atlas_registry()
    templates = set()
    spatial = []
    for kid in bank(subject):
        kc = registry.get_kc(kid)
        binding = kc.visualizer_binding
        name = binding["template_id"]
        templates.add(name)
        params = binding["default_params"]
        assert not validate_params_strict(name, params), (kid, params)
        _, clamped = clamp_and_validate_params(name, params)
        assert not clamped, (kid, params)
        spec = registry.get_sub_kc_bank_spec(kid, seed=0)
        page, _ = _render_step_visualizer(kc, spec)
        if binding.get("scene_id"):
            spatial.append(binding["scene_id"])
            assert 'data-lucern-geom="v1"' in page and get_geom_scene(binding["scene_id"])
        else:
            assert f'data-kit-id="{name}"' in page
            if subtitle := params.get("subtitle_zh"):
                assert html.escape(subtitle) in page
        en = render_visualizer_template(name, None, kc_id=kid, lang="en")
        assert '<html lang="en"' in en and f'data-kit-id="{name}"' in en
        for raw in (page, en):
            assert "<svg" in raw and len(raw.encode("utf-8")) <= 65536
            visible = re.sub(r"(?s)<script.*?</script>|<style.*?</style>", "", raw)
            assert not re.search(r"\bNaN\b|undefinedpx|\$", visible), (kid, name)
    assert len(templates) == ntemplates and len(spatial) == nspatial
    if subject == H:
        assert set(spatial) == {s["scene_id"] for s in records(H, "scenes_v1")}
