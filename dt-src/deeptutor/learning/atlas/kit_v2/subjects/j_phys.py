"""Junior High Physics Kit v2 interactive template builders (nine public templates)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ..shell import (
    _JS_SEG_HELPER,
    _defs_4layer,
    _defs_4layer_extra,
    _doc,
    _safe_float,
    _safe_int,
    _safe_str,
    _seg_group,
    _seg_group_extra,
    _slider,
)
from .j_phys_g6 import (
    _build_phys_measure_thermal_lab as _build_phys_measure_thermal_lab,
)
from .j_phys_g6 import (
    _build_phys_optics_wave_bench as _build_phys_optics_wave_bench,
)
from .j_phys_g6 import _lab_document

_LAB_TERMS = {
    # phys_mech_fbd_lever_v1
    "调整水平推力": "Set horizontal force", "调整动滑轮承重股数": "Change the number of supporting rope strands", "重置 Reset": "Reset",
    "水平受力、杠杆和滑轮组": "Horizontal forces, lever and pulleys", "摩擦、杠杆和滑轮组": "Friction, levers and pulleys",
    "尝试 0 N、15 N 和 16 N，再沿绳子数一数有几段托住动架。": "Try 0 N, 15 N and 16 N. Trace the rope and count how many strands support the moving block.",
    "力的大小": "Force", "承重绳段数": "Supporting strands", "重置": "Reset", "推力 10 N": "Push 10 N", "杠杆转向": "Lever motion",
    "绳端移动 3h": "Free end 3h", "推力、摩擦和杠杆转向": "Push, friction and lever motion",
    "展示竖直向下重力 G、垂直作用线力臂 l 与滑轮承重段数 n": "The panels show weight G, perpendicular moment arm l and supporting strands n.",
    "从静止开始推": "Start from rest", "支持力": "Support", "重力": "Weight", "摩擦": "Friction", "推力": "Push", "静止": "At rest",
    "等臂杠杆": "Equal arms", "支点": "Pivot", "左端下沉": "Left drops", "绕绳与位移": "Rope travel", "承重绳段": "Supports",
    "左、中是两个独立的实验，推力和杠杆右端的力共用数值。右图标出一根绳的绕法。": "The push at left and the force on the right of the lever have equal magnitudes in separate experiments. The final panel shows a single rope.",
    "查看要点说明": "Key Takeaways",
    "左图只研究平动，将各力平移到同一点示意。每次从静止开始，最大静摩擦力和滑动摩擦力均取 15 N。推力为零，水平力箭头消失。": "To study translation, draw the forces from one point. Start each trial from rest. Maximum static and sliding friction are both 15 N. Horizontal arrows disappear at zero push.",
    "中图中轻杆刚要由水平状态释放，竖直力到支点的垂距相同。比较两力，预测哪端下沉。": "The light bar starts horizontal. The vertical forces act at equal perpendicular distances from the pivot. Compare the forces to predict which end drops.",
    "绳长不变，张紧的承重段都竖直。动架升高 h，自由端下移 nh。若绳头系在动架上，该段也承重。": "The rope is taut and its length is fixed. All supporting sections are vertical. A rise of h lowers the free end by nh. Count a rope end attached to the moving block.",
    # phys_hydro_buoyancy_v1
    "调节物块密度": "Adjust the density of the block", "调节左侧水中测点的深度": "Set the depth of the pressure probe at left",
    "液体压强自由液面深度与浮沉水槽": "Pressure below the surface and buoyancy tank", "水中压强与物体浮沉": "Water pressure and buoyancy",
    "改变物体的密度和水中测点的位置，区分排水体积与液体深度。": "Vary the block density and the probe depth. Compare the displaced volume with the depth below the surface.",
    "物块密度 ρ": "Block density ρ", "物": "block", "测点深度": "Probe depth", "水产生的压强 2000 Pa": "Gauge pressure 2000 Pa",
    "排开水的体积": "Displaced volume",
    "展示液体深度压强垂直渐变、矢量力箭 F浮 与 G 及右侧量筒的排水体积": "Pressure increases with depth. The arrows show buoyancy and weight. The scale at right shows displaced volume.",
    "清水 · 密度 1.00 g/cm³": "Water · 1.00 g/cm³", "水面": "Surface", "浮力": "Buoyancy", "排水体积 / mL": "Displaced volume / mL",
    "排水量": "Displaced", "水能流入物块底面": "Water reaches the base",
    "不吸水的均匀正方体体积为 1 L。密度大于水时用可升降的支脚托住。忽略支脚排水和接触面积，取 g = 10 N/kg。": "Adjustable supports hold the uniform nonabsorbent 1 L cube when it is denser than water. Neglect support volume and contact area. Use g = 10 N/kg.",
    "水压不含大气压。完全浸没时，方块中心与测点等深。改变深度后再静止，比较水压和排水量。": "Pressure excludes the atmosphere. For full immersion the centre follows the probe. Compare pressure and displacement at rest at different depths.",
    "漂浮或悬浮时，浮力与重力平衡。物块静止在支脚上时，还要计入向上的支持力。向上两力首尾相接表示相加。": "Buoyancy balances weight when the block floats or is neutrally buoyant. On the feet, the block also has an upward support force. Add the upward arrows tip to tail.",
    "改变的是物块密度，物块总体积保持不变。右侧刻度表示排开水的体积。底面若与槽底密合，不能直接套用本图的浮力模型。": "The block volume is fixed. Read the displaced volume on the right. The model requires water to reach the underside and does not apply to a sealed base.",
    # phys_junior_circuit_em_v1
    "调节滑动变阻器": "Adjust the rheostat", "切换虚拟故障": "Select a simulated fault",
    "反接独立演示线圈的电源": "Reverse the separate coil supply", "定值电阻、变阻器和理想电表": "Fixed resistor, rheostat and ideal meters",
    "串联电路故障与通电线圈": "Series faults and a current-carrying coil",
    "电源恒为 6 V，定值电阻为 10 Ω。移动滑片，观察两表读数。": "The source is 6 V and the fixed resistor is 10 Ω. Move the slider and compare both meters.",
    "接入阻值": "Rheostat", "正常串联": "Series", "R0 断路": "R0 open", "R0 短路": "R0 shorted", "反接演示线圈": "Reverse coil",
    "干路电流 I": "Current I", "电压表 U₀": "Voltage U₀", "电源输出功率 P": "Source power P", "串联电路故障与电流示意": "Series faults and current",
    "电压表跨接定值电阻，电流表测回路电流。另一幅图演示相同大小的电流通过线圈时的磁极。": "The voltmeter spans the fixed resistor. The ammeter measures loop current. A separate coil carries a current of the same magnitude.",
    "恒压电源 6 V": "Supply 6 V", "接入 10 Ω": "In use 10 Ω", "线圈正面电流": "Front current", "右手判断磁极": "Right-hand rule",
    "只在仿真中改变故障。电表理想，表盘自动换挡。线圈为独立示意，电流大小与左图相同，不参与左图分压。": "Simulate faults only. The meters are ideal and auto-ranging. The coil shows the same current magnitude independently and does not share the supply voltage.",
    "电压表跨接在定值电阻位置，电流表串在主回路。移动滑片时，观察两表读数的变化方向。": "The voltmeter spans the fixed resistor and the ammeter is in series. Move the slider. Do the readings change in the same direction?",
    "断路时电流为零，断点两端仍可有电压。短路旁路了定值电阻。若再把变阻器调至零，理想恒压电源模型失效，不能给出有限电流。": "Current is zero across an open circuit but there may be a voltage. Shorting bypasses the fixed resistor. Setting the rheostat to zero then invalidates the ideal source model. No finite current can be predicted.",
    "仅考虑线圈本身的磁场。右手四指沿电流环绕方向弯曲，拇指指向北极。把线圈两端交换，观察磁极的变化。": "Use only the field of the coil. Curl your right fingers with the current. Your thumb points to the north pole. Reverse the supply and observe the ends.",
    # phys_j_motion_st_vt_graph_v1
    "选择运动学图像模式": "Select a motion graph", "滑动时间 t 观测频闪轨迹与图像": "Move the time slider to inspect the strobe trail and graphs",
    "调整初速度 v0": "Change initial speed v0", "调整甲车每秒的速度变化": "Set the change in speed per second for car A",
    "运动小车频闪直道与 x-t v-t 双图面积斜率联动": "Compare strobe marks, the position graph and area under the velocity graph",
    "小车的频闪记录和运动图像": "Strobe marks and motion graphs",
    "对照位置与速度两张图，在同一时刻读取甲车的运动状态。": "Read position and velocity at the same instant for car A.", "匀速直线运动": "Constant speed",
    "变速与刹停": "Variable speed and braking", "双车追及相遇": "Two cars", "时间": "Time", "初速": "Initial speed",
    "甲每秒速度变化:": "Change in speed of A per second", "甲走过的路程 = 0.0 m": "Distance of A = 0.0 m",
    "瞬时速度 v = 0.0 m/s": "Speed v = 0.0 m/s", "平均速度 v̄ = 0.0 m/s": "Mean speed = 0.0 m/s",
    "图像关系: v-t 面积 = s": "Area under v–t = s", "频闪运动小车与 x-t 斜率、v-t 面积等价实时联动": "Car positions, slope and area",
    "上部直道标尺显示小车频闪残影，下部并列 x-t 与 v-t 图像实时同步斜率与面积": "The strobe trail is above the position and velocity graphs. Read the slope and the area at the same instant.",
    "频闪间隔 1.0 s": "Strobe every 1.0 s", "位置变化看两点之差": "Position change = difference", "面积 s = 0.0 m": "Area s = 0.0 m",
    "v-t 面积 = 甲的路程": "Area gives distance here",
    "以地面为参照物，向右为正。甲车从原点出发，刹停后保持静止。可按每秒的行程读左图，右图为速度随时间的变化。": "Use the ground frame with right positive. A starts from the origin and stays at rest after stopping. Compare successive positions on the left with velocity on the right.",
    "甲车每隔 1 s 留下一处标记。匀速时间距相等，减速时间距缩小。橙色是甲，蓝色是乙。": "A leaves a mark every second. Equal spacing indicates constant speed. Closer marks show slowing. A is orange and B is blue.",
    "右图阴影用矩形、三角形或梯形计面积，对应甲走过的路程。这里没有掉头。若允许反向运动，横轴下方的面积应记负来计算位移。": "Add the rectangular, triangular or trapezoidal shaded areas to find distance for A. It never reverses. If it did, areas below the axis would count as negative for displacement.",
    "追及时，乙在前方 10 m 处出发，其匀速速度比甲的初速度大 0.6 m/s。两车在平行车道上行驶，左图两线相交表示两车并排。": "B starts 10 m ahead at a constant speed 0.6 m/s above the initial speed of A. The cars use parallel lanes. Intersections on the position graph mean they are side by side.",
    # phys_j_energy_work_pulley_v1
    "选择功与机械能装置模式": "Choose a device for the work and energy experiment",
    "切换承担物重的有效绳段数 n": "Change the number n of supporting rope segments", "调整重物重力大小": "Set the weight of the load",
    "调节动架重、摩擦力或损耗比例": "Adjust moving block weight, friction or energy loss",
    "调整提升高度或下落高度 h": "Change the lift or drop height h",
    "滑轮组有效绳段计数、斜面效率与滚摆机械能条图": "Count pulley strands and compare work and energy on the ramp and wheel",
    "滑轮组、斜面与滚摆": "Pulleys, ramps and a descending wheel",
    "追踪输入功和能量去向。柱高按本次的总功或初始能量归一。": "Trace the input work and energy transfers. Bars are scaled to total work or initial energy for each run.",
    "滑轮组绕线 n=2..4": "Pulley · n = 2 to 4", "斜面省力与效率": "Ramp efficiency", "滚摆动能势能转化": "Wheel energy",
    "绳段数": "Supporting segments", "物重": "Load weight", "动架重": "Moving block weight", "提升高度": "Lift height",
    "拉力 F = 25.0 N": "Pull F = 25.0 N", "绳端移动 s = nh = 7.5 m": "Free end s = nh = 7.5 m",
    "有用功 W_有 = 150 J": "Useful work = 150 J", "机械效率 η = 80.0%": "Efficiency η = 80.0%",
    "机械功、滑轮组绕线绳段数 n 与动能势能实时转化条形图": "Pulley rig and energy bars",
    "左侧展示滑轮绕线/斜面/滚摆装置受力与运动，右侧展示有用功、额外功与机械能实时柱状分布": "Forces and motion appear at left. The bars compare useful work, extra work and mechanical energy.",
    "有效承重绳段 n = 3": "Supporting strands n = 3", "能量分布 / J": "Energy / J", "有用": "Useful", "总功": "Total", "额外": "Extra",
    "忽略绳重和摩擦。匀速提升时，承重绳段共同承担物重和动架重。": "Ignore friction and rope weight. At constant speed the supporting strands carry both the load and the moving block.",
    "绳长不变。动架升高 h 时，自由端下移 nh，拉力等于物重与动架重之和除以 n。提升动架也要做功。": "The rope length is fixed. When the moving block rises h, the free end descends nh. Divide the combined weight by n to find the pull. Lifting the block also takes work.",
    "斜面长为高度的两倍。沿斜面向上匀速拉动时，输入功等于物体增加的重力势能和克服摩擦做的功之和。摩擦很大时未必省力。": "The slope length is twice the rise. At constant uphill speed, input work equals the gain in gravitational potential energy plus work against friction. With high friction the pull may exceed the weight.",
    "滚摆从静止开始下降，最低点为零势能面。指定减少的势能中有一部分转化为内能，其余转化为平动与转动动能。改变损耗比例，比较三项之和。": "The wheel starts at rest. Potential energy is zero at the bottom. Part of the decrease becomes internal energy and the rest goes into translation and rotation. Change the loss fraction and check the sum.",
    # phys_j_em_motor_generator_v1
    "选择电磁转换、焦耳热或串联分压实验": "Select a motor, a generator, Joule heating or voltage division",
    "串联分压": "Voltage division", "接入电阻:": "Rheostat:", "改变变阻器接入的阻值": "Adjust rheostat resistance",
    "旋转矩形线圈角度 theta": "Rotate the rectangular coil through angle θ", "反转电源极性或发电机转向": "Reverse supply polarity or generator rotation",
    "调整右侧焦耳热瓶电阻 R2": "Change resistance R2 in the right flask", "电动机通电转动、发电机电磁感应与焦耳定律实验台": "Motor forces, generator induction and Joule heating",
    "电动机、发电机与焦耳热": "Motors, generators and Joule heating",
    "改变转角，核对磁场、线圈电流和受力。切换到双瓶实验比较电热量。": "Turn the coil to compare the field, current and force. Switch to the two flasks to compare heat transfer.",
    "电动机·通电受力": "Motor force", "发电机·电磁感应": "Generator induction", "焦耳定律双瓶对比": "Joule heating", "线圈转角 θ:": "Coil angle θ",
    "反转:": "Reverse", "正向": "Forward", "电阻": "Resistance", "模式: 电动机 (电能→机械能)": "Motor (electrical → mechanical)",
    "外电路: 直流电源供电": "DC supply", "转角 θ = 45°": "Angle θ = 45°", "橙色边受力向上": "Orange side pushed up", "电动机与发电机结构对比及焦耳定律产热实验台": "Motor, generator and Joule heating",
    "对比有电源电动机与无电源发电机外电路差异，转动线圈观察受力与电流方向周期变化": "Compare a motor fed by a supply with an externally driven generator. Rotate the coil to track current and force.",
    "沿转轴观察 · 箭头示受力": "End view · Force arrows", "点向外，叉向内，空圈无电流": "Dot out, cross in, ring off", "直流电源": "DC supply",
    "橙色边的相对电流": "Orange side · relative current", "电能 → 机械能": "Electrical → mechanical", "左瓶 R": "Left R", "右瓶 R": "Right R",
    "串联电阻的产热比": "Heat ratio in series", "直流电动机 · 换向器": "DC motor · commutator",
    "从轴端看，橙色边在正右方时转角为零，向上转为正。电流离开纸面为正。": "Viewed along the axis, the orange side starts at the right. Counterclockwise is positive. Positive current points out of the page.",
    "电动机采用单线圈、理想换向器和恒定电流大小的模型。在 90°、270° 换向瞬间按断流处理，已转动的线圈靠惯性越过该位置。": "An ideal commutator reverses the current in a single coil. Its magnitude is constant except at 90° and 270°, where the circuit opens briefly and inertia carries the coil through.",
    "发电机由外力匀速带动，正向为逆时针。回路闭合、总电阻不变，忽略自感。感应电流的磁场力阻碍转动。直流电动机与交流发电机要从能量流向和工作过程区分。": "The generator turns at constant speed, counterclockwise by default. The resistive circuit is closed and self-inductance is negligible. Magnetic forces oppose rotation. Follow the energy flow to distinguish motor and generator.",
    "焦耳热模式下两电阻串联，电流恒为 1 A，通电 10 s。比较等时间的电热量，不把柱高当成实际温度。": "In heating mode the series current is 1 A for 10 s. Bar height shows heat produced, not temperature.",
    # phys_j_thermal_engine_v1
    "切换四冲程循环与热机效率分析": "Choose the four-stroke cycle or efficiency", "切换四冲程": "Select a stroke",
    "调节热机效率百分比": "Adjust the efficiency as a percentage", "内燃机四冲程与热机效率能流图": "Four-stroke cycle and energy flow", "汽油机的四个冲程与效率": "Gasoline engine cycle and efficiency",
    "观察气门、活塞和曲轴，再把燃料放热量分为有用功和其他能量。": "Watch the valves, piston and crankshaft. Trace fuel energy into useful work and other forms.",
    "四冲程气缸": "Four strokes", "热机效率 η": "Efficiency η", "冲程步进:": "Stroke", "3-做功(内→机)": "3 – Power",
    "热机效率 η:": "Efficiency η", "当前冲程": "Stroke", "冲程特点": "Energy or gas flow", "内能 → 机械能": "Internal → mechanical",
    "循环换算": "Cycle", "4冲程 = 飞轮2转 = 做功1次": "4 strokes, 2 turns, 1 power stroke", "内燃机四冲程原理与热机效率实验台": "Four-stroke cycle and efficiency",
    "观察单缸四冲程汽油机各冲程的活塞运动方向、气门开闭和同一循环的能量分配": "Track piston motion, valve positions and energy transfers during one cycle of a single-cylinder gasoline engine.",
    "进气门": "Intake", "排气门": "Exhaust", "做功 · 活塞下行": "Power · piston down", "热机总燃料放热 Q": "Fuel energy Q", "放": "in",
    "有用机械功 W=35%": "Useful work 35%", "其他能量占比 65%": "Other energy 65%", "每缸每循环有一次做功冲程": "One power stroke per cylinder per cycle",
    "理想化的单缸四冲程汽油机。箭头表示活塞运动方向，进、排气门下移表示开启。右图按燃料完全燃烧放出的热量计算效率。": "A simplified single-cylinder engine. The arrow indicates piston motion. A lowered valve is open. Efficiency uses the energy released by complete combustion.",
    "吸气时进气门开，活塞下行。压缩时两门关，活塞上行，混合气体内能增大。压缩末期点火。": "The intake valve opens as the piston moves down. Both valves close during compression. The piston rises, increasing the internal energy of the mixture. Ignition occurs near the end of compression.",
    "做功时两门关，高温燃气推动活塞下行，亮色表示高温燃气。排气时排气门开，活塞上行。": "Hot gases drive the piston down with both valves closed. Bright shading marks hot gas. The exhaust valve opens as the piston rises.",
    "每循环曲轴转两圈。若转速是 1200 r/min，每秒转 20 圈，单缸每秒做功 10 次。废气、散热、摩擦等使有用功小于燃料放热量。": "Two crankshaft turns make one cycle. At 1200 r/min the shaft turns 20 times per second and one cylinder delivers 10 power strokes per second. Exhaust gases, heat loss and friction reduce useful work.",
}


def _build_phys_mech_fbd_lever(params: dict[str, Any]) -> str:
    n_ropes = _safe_int(params.get("n", 3), 3, lo=2, hi=5)
    push_n = _safe_int(params.get("push", 10), 10, lo=0, hi=30)
    body = f"""<section class="ctrl-bar">
  <label for="ml-f">力的大小 <i class="lk-var">F</i> (<i class="lk-var">f</i><sub>max</sub>=15N): <strong id="ml-fv">{push_n} N</strong>
    <input id="ml-f" class="lk-slider" type="range" min="0" max="30" value="{push_n}" aria-label="调整水平推力">
  </label>
  <label for="ml-n">承重绳段数 <i class="lk-var">n</i>: <strong id="ml-nv">{n_ropes}</strong>
    <input id="ml-n" class="lk-slider" type="range" min="2" max="5" value="{n_ropes}" aria-label="调整动滑轮承重股数">
  </label>
  <button type="button" id="ml-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <span class="lk-kpi" id="ml-out">推力 {push_n} N</span>
  <span class="lk-kpi" id="ml-turn">杠杆转向</span><span class="lk-kpi" id="ml-end">绳端移动 {n_ropes}h</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="水平受力、杠杆和滑轮组">
      <title>推力、摩擦和杠杆转向</title>
      <desc>展示竖直向下重力 G、垂直作用线力臂 l 与滑轮承重段数 n</desc>
      {_defs_4layer("pmfl")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="640" height="400" rx="10" fill="url(#pmfl-dots)"/>
      <g data-s="1">
        <text x="114" y="37" class="th" text-anchor="middle">从静止开始推</text>
        <line x1="29" y1="240" x2="201" y2="240" stroke="var(--border-bright)" stroke-width="2.2"/>
        <rect x="77" y="163" width="76" height="76" rx="4" fill="url(#pmfl-g-acc)" stroke="var(--text)" stroke-width="1.6"/>
        <path d="M115 201V293" stroke="var(--text)" fill="none" stroke-width="2.1" marker-end="url(#pmfl-ah-txt)"/>
        <line x1="115" y1="201" x2="115" y2="109" stroke="var(--text)" stroke-width="2.1" marker-end="url(#pmfl-ah-txt)"/>
        <line id="ml-push-arr" x1="115" y1="201" x2="152" y2="201" stroke="var(--accent)" stroke-width="2.3" marker-end="url(#pmfl-ah-acc)"/>
        <line id="ml-fric-arr" x1="115" y1="201" x2="78" y2="201" stroke="var(--info)" stroke-width="2.3" marker-end="url(#pmfl-ah-info)"/>
        <circle cx="115" cy="201" r="3" fill="var(--text)"/>
        <text class="ts" x="125" y="112">支持力</text><text class="ts" x="125" y="290">重力</text>
        <text class="ts lk-halo" x="68" y="182" text-anchor="end">摩擦</text>
        <text class="ts lk-halo" x="164" y="182">推力</text>
        <text class="th" id="ml-f-lbl" x="114" y="340" text-anchor="middle">静止</text>
      </g>
      <g data-s="2">
        <text class="th" x="314" y="37" text-anchor="middle">等臂杠杆</text>
        <g id="ml-lever-g">
          <path d="M304 217 L314 197 324 217Z" fill="var(--info)"/>
          <path d="M234 195H394" stroke="var(--text)" stroke-width="4"/>
          <path d="M245 195V129 M314 195V129 M383 195V129" fill="none" stroke="var(--text-2)" stroke-dasharray="4 3"/>
          <path d="M245 149H383 M245 158H254V149 M374 149V158H383" fill="none" stroke="var(--info)" stroke-width="1.8"/>
          <line x1="245" y1="195" x2="245" y2="240" stroke="var(--info)" stroke-width="2.3" marker-end="url(#pmfl-ah-info)"/>
          <line id="ml-lev-f" x1="383" y1="195" x2="383" y2="225" stroke="var(--accent)" stroke-width="2.3" marker-end="url(#pmfl-ah-acc)"/>
          <text class="t" x="279" y="136" text-anchor="middle">l</text><text class="t" x="349" y="136" text-anchor="middle">l</text>
          <text class="ts" x="245" y="273" text-anchor="middle">15 N</text>
          <text class="ts" x="383" y="307" text-anchor="middle" id="ml-force">F</text>
          <text class="ts" x="314" y="236" text-anchor="middle">支点</text>
        </g>
        <text class="th" x="314" y="340" text-anchor="middle" id="ml-side">左端下沉</text>
      </g>
      <g data-s="3">
        <text class="th" x="528" y="37" text-anchor="middle">绕绳与位移</text>
        <line x1="435" x2="621" y1="54" y2="54" stroke="var(--text-2)" stroke-width="3"/>
        <g id="ml-pulley"></g>
        <text class="th" x="528" y="340" text-anchor="middle" id="ml-count">承重绳段</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>左、中是两个独立的实验，推力和杠杆右端的力共用数值。右图标出一根绳的绕法。</figcaption>
  <ol class="ve-cap">
    <li>左图只研究平动，将各力平移到同一点示意。每次从静止开始，最大静摩擦力和滑动摩擦力均取 15 N。推力为零，水平力箭头消失。</li>
    <li>中图中轻杆刚要由水平状态释放，竖直力到支点的垂距相同。比较两力，预测哪端下沉。</li>
    <li>绳长不变，张紧的承重段都竖直。动架升高 h，自由端下移 nh。若绳头系在动架上，该段也承重。</li>
  </ol>
</figure>"""
    js = _PULLEY_RIG_JS + """
(function(){
  function el(k){return document.getElementById('ml-'+k);}
  function arrow(k,len){
    var a=el(k);a.style.display=len?'inline':'none';a.setAttribute('x2',+a.getAttribute('x1')+len);
  }
  function upd(){
    var p=+el('f').value,n=+el('n').value,fr=Math.min(p,15);
    var turn=p===15?labText('平衡', 'Balanced'):p>15?labText('右端下沉', 'Right drops'):labText('左端下沉', 'Left drops');
    el('fv').textContent=p+' N';el('nv').textContent=String(n);
    arrow('push-arr',p*3);arrow('fric-arr',-fr*3);
    el('lev-f').style.display=p?'inline':'none';el('lev-f').setAttribute('y2',195+3*p);
    el('force').textContent=p+' N';el('side').textContent=turn;
    el('f-lbl').textContent=p>15?labText('向右加速', 'Accelerating right'):p===15?labText('刚好静止', 'At the limit'):labText('静止', 'At rest');
    el('out').textContent=(p>15?labText('滑动摩擦力 ', 'Kinetic friction '):labText('静摩擦力 ', 'Static friction '))+fr+labText(' N，水平合力 ', ' N, net force ')+(p-fr)+' N';
    el('turn').textContent=labText('杠杆 · ', 'Lever · ')+turn;el('end').textContent=labText('绳端移动 ', 'Free end travel ')+n+'h';
    var g=el('pulley');while(g.firstChild)g.removeChild(g.firstChild);
    drawRig(g,n,528,140,8,labText('重物', 'Load'),'pmfl-ah-acc');
    el('count').textContent=labText('承重 ', 'Supports ')+n+labText(' 段', ' strands');
  }
  [document.getElementById('ml-n'),document.getElementById('ml-f')].forEach(function(e){e.addEventListener('input',upd);e.addEventListener('change',upd);});
  document.getElementById('ml-reset').addEventListener('click',function(){el('f').value='""" + str(push_n) + """';el('n').value='""" + str(n_ropes) + """';upd();});
  upd();
})();"""
    return _lab_document(
        _doc, _LAB_TERMS, params, register="blueprint",
        title="摩擦、杠杆和滑轮组",
        subtitle="尝试 0 N、15 N 和 16 N，再沿绳子数一数有几段托住动架。",
        body_html=body,
        script_js=js,
    )

# One continuous, inextensible rope. Alternating upper and lower sheaves
# give exactly n supporting legs, including a tie on the block for odd n.
_PULLEY_RIG_JS = """
function drawRig(g,n,c,span,dy,load,marker){
  var ns=g.namespaceURI||'',gap=span/n,x=c-span/2,r=gap/2,top=99,bottom=237-dy,base=bottom+r+8;
  var ink='var(--text)',accent='var(--accent)',info='var(--info)',axle='var(--text-2)';
  function add(tag,attrs){
    var e=document.createElementNS(ns,tag);
    for(var k in attrs)e.setAttribute(k,String(attrs[k]));
    g.appendChild(e);return e;
  }
  function line(x1,y1,x2,y2,color,w){
    return add('line',{x1:x1,y1:y1,x2:x2,y2:y2,stroke:color,'stroke-width':w});
  }
  var start=n%2?bottom:54,rope='M'+x+' '+start,mid=x+(n-1)*gap/2;
  add('circle',{cx:x,cy:start,r:4,fill:ink});
  if(n%2)line(x,bottom,x,base,axle,2);
  var first=n%2?x:x+r,last=x+(n-1)*gap-r;
  line(first,base,last,base,axle,3);line(mid,base,mid,base+10,axle,2);
  for(var i=0;i<n;i++){
    var down=(n-i)%2===0,y=down?bottom:top,cx=x+gap*i+r;
    line(cx,y,cx,down?base:54,axle,2);
    add('circle',{cx:cx,cy:y,r:r-1.6,fill:'var(--surface)',stroke:down?accent:ink,'stroke-width':1.4});
    add('circle',{cx:cx,cy:y,r:2.5,fill:axle});
    rope+=' V'+y+' a'+r+' '+r+' 0 0 '+(down?0:1)+' '+gap+' 0';
  }
  var tip=142+n*dy;
  add('path',{d:rope+' V'+tip,stroke:info,'stroke-width':2.3,fill:'none','data-rope-legs':n});
  line(x+span,tip,x+span,tip+22,accent,2.4).setAttribute('marker-end','url(#'+marker+')');
  add('rect',{x:mid-33,y:base+10,width:66,height:33,rx:5,fill:'var(--accent-dim)',stroke:accent,'stroke-width':1.6});
  add('text',{x:mid,y:base+32,'text-anchor':'middle',class:'t lk-halo'}).textContent=load;
}
"""


_PRESET_READY = """
window.addEventListener('load',function(){
  var tag=document.querySelector('meta[name="lucern-kit-nonce"]');
  if(tag&&window.parent!==window)window.parent.postMessage({
    type:'lk:ready',v:2,nonce:tag.content,engine:'html_kit_v2',
    kit_id:document.body.getAttribute('data-kit-id'),capabilities:['set-params']
  },'*');
});
"""


def _build_phys_hydro_buoyancy(params: dict[str, Any]) -> str:
    rho_raw = _safe_float(params.get("rho_obj", 0.8), 0.8, lo=0.5, hi=2.0)
    rho_obj = round(rho_raw * 10, 2)
    depth_cm = _safe_int(params.get("depth_cm", 20), 20, lo=5, hi=30)
    body = f"""<section class="ctrl-bar">
  <label for="hb-rho">物块密度 &rho;<sub>物</sub>: <strong id="hb-rv">{rho_obj / 10:.3g} g/cm³</strong>
    <input id="hb-rho" class="lk-slider" type="range" min="5" max="20" step="0.01" value="{rho_obj}" aria-label="调节物块密度">
  </label>
  <label for="hb-h">测点深度 <i class="lk-var">h</i>: <strong id="hb-hv">{depth_cm} cm</strong>
    <input id="hb-h" class="lk-slider" type="range" min="5" max="30" value="{depth_cm}" aria-label="调节左侧水中测点的深度">
  </label>
  <button type="button" id="hb-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar">
  <span class="lk-kpi" id="hb-out">水产生的压强 {depth_cm * 100} Pa</span>
  <span class="lk-kpi" id="hb-kpi-v">排开水的体积</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="液体压强自由液面深度与浮沉水槽">
      <title>水中压强与物体浮沉</title>
      <desc>展示液体深度压强垂直渐变、矢量力箭 F浮 与 G 及右侧量筒的排水体积</desc>
      {_defs_4layer("phb")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="640" height="400" rx="10" fill="url(#phb-dots)"/>
      <defs>
        <linearGradient id="phb-depth" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="var(--info)" stop-opacity="0.10"/>
          <stop offset="100%" stop-color="var(--info)" stop-opacity="0.32"/>
        </linearGradient>
      </defs>
      <g data-s="1">
        <rect x="80" y="120" width="306" height="218" fill="url(#phb-depth)"/>
        <polyline points="80,75 80,338 386,338 386,75" fill="none" stroke="var(--text)" stroke-width="2.4"/>
        <line x1="80" y1="120" x2="386" y2="120" stroke="var(--info)" stroke-dasharray="6 3" stroke-width="2"/>
        <text class="th" x="230" y="40" text-anchor="middle">清水 · 密度 1.00 g/cm³</text>
        <text class="ts" x="104" y="100">水面</text>
        <line id="hb-hline" x1="107" y1="120" x2="107" y2="240" stroke="var(--info)" stroke-width="2" marker-start="url(#phb-ah-info)" marker-end="url(#phb-ah-info)"/>
        <circle id="hb-spot" cx="107" cy="240" r="4" fill="var(--info)"/>
        <text id="hb-hlbl" class="t lk-halo" x="118" y="190">20 cm</text>
      </g>
      <g data-s="2">
        <path id="hb-stand" d="M209 338V330 M257 338V330" stroke="var(--text)" stroke-width="2.6"/>
        <rect id="hb-blk" x="203" y="108" width="60" height="60" fill="var(--surface)" fill-opacity="0.72" stroke="var(--text)" stroke-width="2"/>
        <line id="hb-vf" x1="233" x2="233" y1="138" y2="114" stroke="var(--ok)" stroke-width="2.6" marker-end="url(#phb-ah-ok)"/>
        <line id="hb-vg" x1="233" x2="233" y1="138" y2="162" stroke="var(--accent)" stroke-width="2.6" marker-end="url(#phb-ah-acc)"/>
        <line id="hb-vn" x1="233" x2="233" y1="262" y2="247" stroke="var(--info)" stroke-width="2.6" marker-end="url(#phb-ah-info)" style="display:none"/>
        <text id="hb-f-lbl" class="ts lk-halo" x="275" y="114">浮力</text>
        <text id="hb-g-lbl" class="ts lk-halo" x="275" y="162">重力</text>
        <text id="hb-n-lbl" class="ts lk-halo" x="275" y="237" style="display:none">支持力</text>
      </g>
      <g data-s="3">
        <path d="M435 113V330H554V113" fill="none" stroke="var(--text)" stroke-width="2.2"/>
        <rect id="hb-cup-fill" x="437" y="180" width="115" height="148" fill="url(#phb-g-info)"/>
        {''.join(f'<path d="M535 {328-i*19}H554" stroke="var(--text-2)" stroke-width="1.4"/>' for i in range(11))}
        {''.join(f'<text class="ts" x="565" y="{333-i*19}">{i*100}</text>' for i in [0,5,10])}
        <text class="th" x="515" y="89" text-anchor="middle">排水体积 / mL</text>
        <text id="hb-cup-lbl" class="t" x="495" y="365" text-anchor="middle">排水量</text>
        <text class="th" x="224" y="385" text-anchor="middle">水能流入物块底面</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>不吸水的均匀正方体体积为 1 L。密度大于水时用可升降的支脚托住。忽略支脚排水和接触面积，取 g = 10 N/kg。</figcaption>
  <ol class="ve-cap">
    <li>水压不含大气压。完全浸没时，方块中心与测点等深。改变深度后再静止，比较水压和排水量。</li>
    <li>漂浮或悬浮时，浮力与重力平衡。物块静止在支脚上时，还要计入向上的支持力。向上两力首尾相接表示相加。</li>
    <li>改变的是物块密度，物块总体积保持不变。右侧刻度表示排开水的体积。底面若与槽底密合，不能直接套用本图的浮力模型。</li>
  </ol>
</figure>"""
    js = """
(function(){
  function el(k){return document.getElementById('hb-'+k);}
  function txt(k,v){el(k).textContent=v;}
  function set(k,a,v){el(k).setAttribute(a,v);}
  function draw(k,a,b){set(k,'y1',a);set(k,'y2',b);}
  function value(x){return +x.toFixed(3);}
  function upd(){
    var rho=+el('rho').value/10,depth=+el('h').value,frac=Math.min(1,rho),bottom=rho>1;
    var y=rho>=1?90+6*depth:60+60*frac,cy=y+30;
    set('stand','d','M209 338V'+(y+60)+' M257 338V'+(y+60));
    el('stand').style.display=bottom?'inline':'none';
    var weight=10*rho,buoy=10*frac,normal=weight-buoy;
    var state=bottom?labText('由支脚托住，撤去支脚会沉底', 'Supported, otherwise sinks'):rho===1?labText('悬浮', 'Neutral buoyancy'):labText('漂浮', 'Floating');
    txt('rv',value(rho)+' g/cm³');txt('hv',depth+' cm');
    set('blk','y',y);set('blk','stroke',rho===1?'var(--ok)':'var(--text)');set('blk','stroke-width',rho===1?3:2);
    draw('vf',cy,cy-3*buoy);draw('vg',cy,cy+3*weight);
    draw('vn',cy-3*buoy,cy-3*weight);
    el('vn').style.display=el('n-lbl').style.display=bottom?'inline':'none';
    set('f-lbl','y',cy-3*buoy+5);set('g-lbl','y',cy+3*weight+4);
    set('n-lbl','y',cy-3*buoy-22);
    txt('f-lbl',labText('浮力 ', 'Buoyancy ')+value(buoy)+' N');txt('g-lbl',labText('重力 ', 'Weight ')+value(weight)+' N');txt('n-lbl',labText('支持 ', 'Support ')+value(normal)+' N');
    set('hline','y2',120+6*depth);set('spot','cy',120+6*depth);set('hlbl','y',125+3*depth);txt('hlbl',depth+' cm');
    set('cup-fill','y',328-190*frac);set('cup-fill','height',190*frac);
    txt('cup-lbl',Math.round(frac*1000)+' mL');
    txt('kpi-v',labText('占物体体积的 ', 'Fraction submerged ')+value(100*frac)+'%');
    txt('out',state+labText(' · 测点处水压 ', ' · Gauge pressure ')+100*depth+' Pa');
  }
  ['hb-h','hb-rho'].forEach(function(id){
    var input=document.getElementById(id);input.addEventListener('input',upd);input.addEventListener('change',upd);
  });
  document.getElementById('hb-reset').addEventListener('click',function(){el('rho').value='""" + str(rho_obj) + """';el('h').value='""" + str(depth_cm) + """';upd();});
  upd();
})();"""
    return _lab_document(
        _doc, _LAB_TERMS, params, register="instrument",
        title="水中压强与物体浮沉",
        subtitle="改变物体的密度和水中测点的位置，区分排水体积与液体深度。",
        body_html=body,
        script_js=js + _PRESET_READY,
    )


def _build_phys_junior_circuit_em(params: dict[str, Any]) -> str:
    r_rh = _safe_int(params.get("r_rh", 10), 10, lo=0, hi=20)
    fault = _safe_str(params.get("fault"), "normal")
    if fault not in ("normal", "open_r0", "short_r0"):
        fault = "normal"
    seg_flt = _seg_group(
        "jc-flt",
        "切换虚拟故障",
        [("normal", "正常串联"), ("open_r0", "R0 断路"), ("short_r0", "R0 短路")],
        fault,
    )
    body = f"""<section class="ctrl-bar">
  <label for="jc-r">接入阻值 <strong id="jc-rv">{r_rh} &Omega;</strong>
    <input class="lk-slider" id="jc-r" type="range" min="0" max="20" value="{r_rh}" aria-label="调节滑动变阻器">
  </label>
  {seg_flt}
  <label for="jc-swap"><input id="jc-swap" type="checkbox" aria-label="反接独立演示线圈的电源"> 反接演示线圈</label>
  <button type="button" id="jc-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>干路电流 I</span><strong id="jc-k-i">0.30 A</strong></div>
  <div class="lk-kpi"><span>电压表 U₀</span><strong id="jc-k-u">3.00 V</strong></div>
  <div class="lk-kpi"><span>电源输出功率 P</span><strong id="jc-k-p">1.80 W</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="定值电阻、变阻器和理想电表">
      <title>串联电路故障与电流示意</title>
      <desc>电压表跨接定值电阻，电流表测回路电流。另一幅图演示相同大小的电流通过线圈时的磁极。</desc>
      {_defs_4layer("jc")}
      <rect x="0" y="0" width="640" height="400" fill="url(#jc-dots)"></rect>
      <g data-s="1">
        <path id="jc-loop" d="M207 290H50V103H105 M185 103H245 M228 290H384V226 M384 186V70" stroke="var(--text)" stroke-width="2.4" fill="none"/>
        <path d="M207 269V311 M228 278V302" stroke="var(--text)" stroke-width="3"/>
        <text class="th" x="184" y="277">+</text><text class="th" x="239" y="277">−</text>
        <text class="ts" x="218" y="337" text-anchor="middle">恒压电源 6 V</text>
        <rect id="jc-r0-box" x="105" y="90" width="80" height="26" fill="var(--surface)" stroke="var(--accent)" stroke-width="2.4"/>
        <g id="jc-break" style="display:none">
          <path d="M105 103H128L156 87 M162 103H185" fill="none" stroke="var(--risk)" stroke-width="2.6"/>
          <circle cx="128" cy="103" r="3.3" fill="var(--risk)"/><circle cx="162" cy="103" r="3.3" fill="var(--risk)"/>
        </g>
        <path id="jc-bypass" d="M80 103V50H210V103" stroke="var(--risk)" fill="none" stroke-width="2.6" style="display:none"/>
        <text class="t" x="145" y="76" text-anchor="middle" id="jc-label">R₀ · 10 Ω</text>
        <path d="M80 103V186H125 M165 186H210V103" stroke="var(--info)" fill="none" stroke-width="2"/>
        <circle cx="80" cy="103" r="3.7" fill="var(--text)"/><circle cx="210" cy="103" r="3.7" fill="var(--text)"/>
        <circle cx="145" cy="186" r="20" fill="var(--surface)" stroke="var(--info)" stroke-width="2"/>
        <text x="145" y="192" class="th" text-anchor="middle">V</text>
        <circle cx="384" cy="206" r="20" fill="var(--surface)" stroke="var(--text)" stroke-width="2"/>
        <text x="384" y="212" class="th" text-anchor="middle">A</text>
      </g>
      <g data-s="2">
        <rect x="245" y="90" width="104" height="26" fill="var(--surface)" stroke="var(--text)" stroke-width="2"/>
        <line id="jc-used" x1="245" y1="103" x2="297" y2="103" stroke="var(--accent)" stroke-width="7"/>
        <path id="jc-wiper" d="M384 70H297V90" stroke="var(--accent)" fill="none" stroke-width="2.4" marker-end="url(#jc-ah-acc)"/>
        <text class="ts" id="jc-rh-t" x="298" y="144" text-anchor="middle">接入 10 Ω</text>
        <text class="th" id="jc-status" x="214" y="375" text-anchor="middle">正常串联</text>
      </g>
      <g data-s="3">
        <path d="M450 116 A80 80 0 0 1 588.56 116" stroke="var(--text)" fill="none" stroke-width="2"/>
        <text class="ts" x="444" y="139" text-anchor="middle">0</text>
        <text class="ts" id="jc-half" x="519" y="60" text-anchor="middle">0.3</text>
        <text class="ts" id="jc-full" x="594" y="139" text-anchor="middle">0.6</text>
        <line id="jc-needle" x1="519.28" y1="156" x2="519.28" y2="78" stroke="var(--accent)" stroke-width="2.8"/>
        <circle cx="519.28" cy="156" r="5" fill="var(--text)"/>
        <text class="th" id="jc-amp-t" x="519" y="193" text-anchor="middle">0.30 A</text>
        <text class="ts" x="519" y="240" text-anchor="middle">线圈正面电流</text>
        <rect x="459" y="263" width="120" height="60" rx="12" fill="url(#jc-g-info)" stroke="var(--info)" stroke-width="1.4"/>
        {''.join(f'<line id="jc-coil{i}" x1="{x}" x2="{x}" y1="320" y2="266" stroke="var(--info)" stroke-width="2" marker-end="url(#jc-ah-info)"/>' for i,x in enumerate([477,498,519,540,561]))}
        <text id="jc-left" x="442" y="299" class="th" text-anchor="middle">N</text>
        <text id="jc-right" x="596" y="299" class="th" text-anchor="middle">S</text>
        <text id="jc-polar" class="ts" x="519" y="357" text-anchor="middle">右手判断磁极</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>只在仿真中改变故障。电表理想，表盘自动换挡。线圈为独立示意，电流大小与左图相同，不参与左图分压。</figcaption>
  <ol class="ve-cap">
    <li>电压表跨接在定值电阻位置，电流表串在主回路。移动滑片时，观察两表读数的变化方向。</li>
    <li>断路时电流为零，断点两端仍可有电压。短路旁路了定值电阻。若再把变阻器调至零，理想恒压电源模型失效，不能给出有限电流。</li>
    <li>仅考虑线圈本身的磁场。右手四指沿电流环绕方向弯曲，拇指指向北极。把线圈两端交换，观察磁极的变化。</li>
  </ol>
</figure>
<div class="readout"><span class="pill" id="jc-out">正常串联</span></div>"""
    js = _JS_SEG_HELPER + """
(function(){
  function el(n){return document.getElementById('jc-'+n);}
  function txt(n,s){el(n).textContent=s;}
  function show(n,on){el(n).style.display=on?'inline':'none';}
  function set(n,k,v){el(n).setAttribute(k,String(v));}
  function upd(){
    var r=+el('r').value,mode=_gs('jc-flt','normal'),op=mode==='open_r0',short=mode==='short_r0';
    var invalid=short&&r===0,rev=el('swap').checked;
    var x=245+104*r/20;
    txt('rv',r+' Ω');txt('rh-t',labText('接入 ', 'In use ')+r+' Ω');set('used','x2',x);set('wiper','d','M384 70H'+x+'V90');
    show('break',op);show('r0-box',!op);show('bypass',short);
    set('loop','stroke',invalid?'var(--risk)':'var(--text)');
    txt('label',op?labText('R₀ 断路', 'R₀ open'):short?labText('R₀ 短路', 'R₀ shorted'):'R₀ · 10 Ω');
    txt('status',invalid?labText('电源短路 · 模型失效', 'Supply short · invalid'):op?labText('断点两端有电压', 'Voltage across break'):short?labText('电流绕过定值电阻', 'Resistor bypassed'):labText('两只电阻串联', 'Resistors in series'));
    var current=invalid?null:op?0:6/(short?r:r+10);
    var field=!invalid&&current>0;
    for(var i=0;i<5;i++){
      set('coil'+i,'y1',rev?266:320);set('coil'+i,'y2',rev?320:266);
      set('coil'+i,'marker-end',field?'url(#jc-ah-info)':'none');
      set('coil'+i,'opacity',field?1:0.3);
    }
    txt('left',field?(rev?'S':'N'):'');txt('right',field?(rev?'N':'S'):'');
    txt('polar',invalid?labText('超出模型范围', 'Outside model'):op?labText('电流为零', 'Zero current'):rev?labText('正面电流向下', 'Front current down'):labText('正面电流向上', 'Front current up'));
    show('needle',!invalid);
    if(invalid){
      ['k-i','k-u','k-p','amp-t','half','full'].forEach(function(k){txt(k,'—');});
      txt('out',labText('外电阻为零。实际电源和导线存在电阻，此模型不适用。', 'Zero external resistance. Real wires and sources have resistance. The ideal model is invalid here.'));return;
    }
    var u=op?6:short?0:10*current,range=current>0.6?6:0.6;
    txt('half',range/2);txt('full',range);
    txt('k-i',current.toFixed(2)+' A');txt('k-u',u.toFixed(2)+' V');txt('k-p',(6*current).toFixed(2)+' W');
    txt('amp-t',current.toFixed(2)+' A');
    set('needle','transform','rotate('+(-60+120*current/range)+' 519.28 156)');
    txt('out',labText('变阻器电压 ', 'Rheostat voltage ')+(current*r).toFixed(2)+labText(' V · 电流表量程 0 至 ', ' V · Ammeter range 0 to ')+range+' A');
  }
  _bs('jc-flt',upd);
  ['jc-r','jc-swap'].forEach(function(id){
    var input=document.getElementById(id);input.addEventListener('input',upd);input.addEventListener('change',upd);
  });
  document.getElementById('jc-reset').addEventListener('click',function(){el('r').value='""" + str(r_rh) + """';el('swap').checked=false;_ss('jc-flt','""" + fault + """');upd();});
  upd();
})();"""
    return _lab_document(
        _doc, _LAB_TERMS, params, register="instrument",
        title="串联电路故障与通电线圈",
        subtitle="电源恒为 6 V，定值电阻为 10 Ω。移动滑片，观察两表读数。",
        body_html=body,
        script_js=js + _PRESET_READY,
    )


def _build_phys_j_motion_st_vt_graph(
    params: dict[str, Any],
    *,
    doc_fn: Callable[..., str] = _doc,
) -> str:
    mode = str(params.get("mode", "accel")).strip()
    if mode not in ("uniform", "accel", "chase"):
        mode = "accel"
    t_v = _safe_float(params.get("t"), 3.6, 0.5, 6.0)
    v0_v = _safe_float(params.get("v0"), 2.0, 1.0, 6.0)
    dv_v = _safe_float(params.get("dv"), 1.5, -1.5, 3.0)
    ti, v0i, dvi = int(round(t_v * 10)), int(round(v0_v * 10)), int(round(dv_v * 10))
    body = f"""<section class="ctrl-bar">
  {_seg_group_extra("pjm-mode", "选择运动学图像模式", [("uniform", "匀速直线运动"), ("accel", "变速与刹停"), ("chase", "双车追及相遇")], mode)}
  {_slider("pjm-t", "时间 <i>t</i>", "pjm-tv", f"{t_v:.1f} s", 5, 60, ti, "滑动时间 t 观测频闪轨迹与图像")}
  {_slider("pjm-v0", "初速 <i>v</i><sub>0</sub>", "pjm-vv", f"{v0_v:.1f} m/s", 10, 60, v0i, "调整初速度 v0")}
  {_slider("pjm-dv", "甲每秒速度变化", "pjm-dvv", f"{dv_v:.1f}", -15, 30, dvi, "调整甲车每秒的速度变化")}
  <button type="button" id="pjm-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="readout lk-kpi-bar">
  <span class="pill lk-kpi" id="pjm-k1">甲走过的路程 = 0.0 m</span>
  <span class="pill lk-kpi" id="pjm-k2">瞬时速度 v = 0.0 m/s</span>
  <span class="pill lk-kpi" id="pjm-k3">平均速度 v̄ = 0.0 m/s</span>
  <span class="pill lk-kpi" id="pjm-k4">图像关系: v-t 面积 = s</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="运动小车频闪直道与 x-t v-t 双图面积斜率联动">
      <title>频闪运动小车与 x-t 斜率、v-t 面积等价实时联动</title>
      <desc>上部直道标尺显示小车频闪残影，下部并列 x-t 与 v-t 图像实时同步斜率与面积</desc>
      {_defs_4layer_extra("pjm", 640, 400, '<clipPath id="pjm-trk-clip"><rect x="44" y="24" width="552" height="72" rx="8"/></clipPath><clipPath id="pjm-st-clip"><rect x="52" y="120" width="260" height="240"/></clipPath><clipPath id="pjm-vt-clip"><rect x="360" y="120" width="250" height="240"/></clipPath>')}
      <g data-s="1">
        <rect x="44" y="24" width="552" height="72" rx="8" fill="url(#pjm-wash-i)" stroke="var(--border)"/>
        <line x1="64" y1="76" x2="576" y2="76" stroke="var(--border-bright)" stroke-width="1.6"/>
        <g clip-path="url(#pjm-trk-clip)">
          <g id="pjm-ghosts"></g>
          <rect id="pjm-carA" x="80" y="54" width="28" height="18" rx="4" fill="var(--accent)"/>
          <line id="pjm-vecA" x1="108" y1="63" x2="146" y2="63" stroke="var(--accent)" stroke-width="2" marker-end="url(#pjm-ah-a)"/>
          <rect id="pjm-carB" x="140" y="77" width="28" height="13" rx="4" fill="var(--info)"/>
        </g>
        <text class="ts lk-halo" id="pjm-clbl" x="320" y="42" text-anchor="middle">频闪间隔 1.0 s</text>
      </g>
      <g data-s="2">
        <line x1="56" y1="354" x2="306" y2="354" stroke="var(--border-bright)" stroke-width="1.2" marker-end="url(#pjm-ah-t)"/>
        <line x1="56" y1="364" x2="56" y2="122" stroke="var(--border-bright)" stroke-width="1.2" marker-end="url(#pjm-ah-t)"/>
        <text class="ve-axix-t ts" fill="var(--text-2)" x="312" y="358">t</text>
        <text class="ve-axix-t ts" fill="var(--text-2)" x="68" y="132">x / m</text>
        <text class="ts" id="pjm-smax" x="49" y="164" text-anchor="end">30</text>
      <text class="ts" x="46" y="360" text-anchor="end">0</text>
      <text class="ts" x="294" y="376" text-anchor="middle">6 s</text>
      <path d="M56 159H294V354" stroke="var(--border-bright)" fill="none" stroke-dasharray="4 5"/>
      <g clip-path="url(#pjm-st-clip)">
          <path id="pjm-stA" d="" fill="none" stroke="var(--accent)" stroke-width="2.4"/>
          <path id="pjm-stB" d="" fill="none" stroke="var(--info)" stroke-width="2" stroke-dasharray="5 3"/>
          <polygon id="pjm-stri" points="160,260 210,260 210,220" fill="url(#pjm-wash-a)" stroke="var(--accent)" stroke-width="1.2"/>
          <circle id="pjm-pst" cx="180" cy="240" r="4.5" fill="var(--accent)" stroke="var(--surface)" stroke-width="1.6"/>
        </g>
        <text class="ts lk-halo" x="180" y="384" text-anchor="middle">位置变化看两点之差</text>
      </g>
      <g data-s="3">
        <line x1="364" y1="354" x2="604" y2="354" stroke="var(--border-bright)" stroke-width="1.2" marker-end="url(#pjm-ah-t)"/>
        <line x1="364" y1="364" x2="364" y2="122" stroke="var(--border-bright)" stroke-width="1.2" marker-end="url(#pjm-ah-t)"/>
        <text class="ve-axix-t ts" fill="var(--text-2)" x="610" y="358">t</text>
        <text class="ve-axix-t ts" fill="var(--text-2)" x="380" y="132">v / (m/s)</text>
        <text class="ts" id="pjm-vmax" x="358" y="164" text-anchor="end">12</text>
      <text class="ts" x="352" y="360" text-anchor="end">0</text>
      <text class="ts" x="590" y="376" text-anchor="middle">6 s</text>
      <path d="M364 159H590V354" stroke="var(--border-bright)" fill="none" stroke-dasharray="4 5"/>
      <g clip-path="url(#pjm-vt-clip)">
          <path id="pjm-area" d="" fill="url(#pjm-wash-a)"/>
          <path id="pjm-vtA" d="" fill="none" stroke="var(--accent)" stroke-width="2.4"/>
          <path id="pjm-vtB" d="" fill="none" stroke="var(--info)" stroke-width="2" stroke-dasharray="5 3"/>
          <circle id="pjm-halo-c" cx="470" cy="240" r="14" fill="url(#pjm-halo)"/>
          <circle id="pjm-pvt" cx="470" cy="240" r="4.5" fill="var(--accent)" stroke="var(--surface)" stroke-width="1.6"/>
        </g>
        <text class="ve-el lk-halo" id="pjm-albl" x="512" y="133" text-anchor="middle">面积 s = 0.0 m</text>
        <text class="ts lk-halo" x="486" y="384" text-anchor="middle">v-t 面积 = 甲的路程</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>以地面为参照物，向右为正。甲车从原点出发，刹停后保持静止。可按每秒的行程读左图，右图为速度随时间的变化。</figcaption>
  <ol class="ve-cap">
    <li>甲车每隔 1 s 留下一处标记。匀速时间距相等，减速时间距缩小。橙色是甲，蓝色是乙。</li>
    <li>右图阴影用矩形、三角形或梯形计面积，对应甲走过的路程。这里没有掉头。若允许反向运动，横轴下方的面积应记负来计算位移。</li>
    <li>追及时，乙在前方 10 m 处出发，其匀速速度比甲的初速度大 0.6 m/s。两车在平行车道上行驶，左图两线相交表示两车并排。</li>
  </ol>
</figure>"""
    js = _JS_SEG_HELPER + """
(function(){
  function el(k){return document.getElementById('pjm-'+k);}
  function txt(k,v){el(k).textContent=v;}
  function set(k,a,v){el(k).setAttribute(a,v);}
  function show(k,on){el(k).style.display=on?'inline':'none';}
  function upd(){
    var mode=_gs('pjm-mode','accel'),t=+el('t').value/10,v0=+el('v0').value/10;
    var chase=mode==='chase',a=mode==='uniform'?0:+el('dv').value/10,stop=a<0?-v0/a:7;
    el('dv').disabled=mode==='uniform';
    txt('tv',t.toFixed(1)+' s');txt('vv',v0.toFixed(1)+' m/s');
    txt('dvv',mode==='uniform'?'0 m/s':a.toFixed(1)+' m/s');
    function speed(z){return z>=stop?0:Math.max(0,v0+a*z);}
    function pos(z){var dt=Math.min(z,stop);return (v0+speed(dt))*dt/2;}
    var vb=v0+0.6;
    function second(z){return 10+vb*z;}
    var xm=Math.ceil(Math.max(pos(6),chase?second(6):0,1)),vm=Math.ceil(Math.max(v0,speed(6),chase?vb:0));
    txt('smax',xm);txt('vmax',vm);
    function track(s){return 62+s*410/xm;}
    function p(z,s){return [56+238*z/6,354-195*s/xm];}
    function v(z,s){return [364+226*z/6,354-195*s/vm];}
    var ghost=el('ghosts');while(ghost.firstChild)ghost.removeChild(ghost.firstChild);
    for(var j=0;j<=Math.floor(t);j++){
      var dot=document.createElementNS(ghost.namespaceURI||'','circle');
      dot.setAttribute('cx',track(pos(j))+14);dot.setAttribute('cy','63');dot.setAttribute('r','4');
      dot.setAttribute('fill','var(--accent)');dot.setAttribute('opacity','0.48');ghost.appendChild(dot);
    }
    var s=pos(t),u=speed(t),car=track(s),pt=p(t,s),vt=v(t,u);
    set('carA','x',car);set('vecA','x1',car+28);set('vecA','x2',car+28+70*u/vm);show('vecA',u>1e-9);
    set('carB','x',track(second(t)));show('carB',chase);
    // Exact quadratic segment and the exact stop time, including the area polygon.
    var end=Math.min(6,stop),finish=p(end,pos(end)),ctrl=p(end/2,v0*end/2);
    document.getElementById('pjm-stA').setAttribute('d','M56 354 Q'+ctrl.join(' ')+' '+finish.join(' ')+' H294');
    document.getElementById('pjm-vtA').setAttribute('d','M'+v(0,v0).join(' ')+' L'+v(end,speed(end)).join(' ')+' H590');
    document.getElementById('pjm-stB').setAttribute('d',chase?'M'+p(0,10).join(' ')+' L'+p(6,second(6)).join(' '):'');
    document.getElementById('pjm-vtB').setAttribute('d',chase?'M'+v(0,vb).join(' ')+' H590':'');
    show('stB',chase);show('vtB',chase);
    var edge=Math.min(t,stop);
    document.getElementById('pjm-area').setAttribute('d','M364 354 L'+v(0,v0).join(' ')+' L'+v(edge,speed(edge)).join(' ')+' V354Z');
    set('pst','cx',pt[0]);set('pst','cy',pt[1]);
    ['pvt','halo-c'].forEach(function(k){set(k,'cx',vt[0]);set(k,'cy',vt[1]);});
    var prev=Math.max(0,t-0.8),left=p(prev,pos(prev));
    set('stri','points',[left,[pt[0],left[1]],pt].map(function(m){return m.join(',');}).join(' '));
    var gap=second(t)-s,meet=chase&&a>0?(0.6+Math.sqrt(0.36+20*a))/a:0;
    txt('clbl',chase?(Math.abs(gap)<1e-8?labText('两车并排', 'Side by side'):(gap>0?labText('乙领先 ', 'B leads '):labText('甲领先 ', 'A leads '))+Math.abs(gap).toFixed(3)+' m'):(t>=stop?labText('已刹停，位置不变', 'Stopped · position fixed'):labText('频闪间隔 1 s', 'Strobe every 1 s')));
    txt('albl',labText('面积 ', 'Area ')+s.toFixed(2)+' m');
    txt('k1',labText('甲的路程 ', 'A distance ')+s.toFixed(2)+' m');txt('k2',labText('甲的速度 ', 'A speed ')+u.toFixed(2)+' m/s');
    txt('k3',labText('甲的平均速度 ', 'A mean speed ')+(s/t).toFixed(2)+' m/s');
    txt('k4',chase?(meet>0&&meet<=6+1e-9?labText('并排时刻 ', 'Meeting time ')+meet.toFixed(3)+' s':labText('前 6 s 未并排', 'No meeting within 6 s')):(stop<=6?labText('刹停时刻 ', 'Stopping time ')+stop.toFixed(2)+' s':labText('图中时间 0 至 6 s', 'Time 0–6 s')));
  }
  _bs('pjm-mode',upd);['pjm-t','pjm-v0','pjm-dv'].forEach(function(id){
    var input=document.getElementById(id);input.addEventListener('input',upd);input.addEventListener('change',upd);
  });
  document.getElementById('pjm-reset').addEventListener('click',function(){
    _ss('pjm-mode','""" + mode + """');el('t').value='""" + str(ti) + """';el('v0').value='""" + str(v0i) + """';el('dv').value='""" + str(dvi) + """';upd();
  });upd();
})();"""
    return _lab_document(
        doc_fn, _LAB_TERMS, params, register="instrument",
        title="小车的频闪记录和运动图像",
        subtitle="对照位置与速度两张图，在同一时刻读取甲车的运动状态。",
        body_html=body,
        script_js=js,
    )


def _build_phys_j_energy_work_pulley(
    params: dict[str, Any],
    *,
    doc_fn: Callable[..., str] = _doc,
) -> str:
    mode = str(params.get("mode", "pulley")).strip()
    if mode not in ("pulley", "incline", "pendulum"):
        mode = "pulley"
    n_v = _safe_int(params.get("n"), 3, 2, 4)
    g_obj = _safe_int(params.get("g_obj"), 60, 20, 120)
    g_pul = _safe_int(params.get("g_pul"), 15, 5, 30)
    h_v = _safe_float(params.get("h"), 2.5, 0.5, 4.5)
    hi = int(round(h_v * 10))
    body = f"""<section class="ctrl-bar">
  {_seg_group_extra("pjp-mode", "选择功与机械能装置模式", [("pulley", "滑轮组绕线 n=2..4"), ("incline", "斜面省力与效率"), ("pendulum", "滚摆动能势能转化")], mode)}
  {_slider("pjp-n", "绳段数 <i>n</i>", "pjp-nv", str(n_v), 2, 4, n_v, "切换承担物重的有效绳段数 n")}
  {_slider("pjp-go", "物重 <i>G</i><sub>物</sub>", "pjp-gov", f"{g_obj} N", 20, 120, g_obj, "调整重物重力大小")}
  {_slider("pjp-gp", "<span id='pjp-param'>动架重</span>", "pjp-gpv", f"{g_pul} N", 5, 30, g_pul, "调节动架重、摩擦力或损耗比例")}
  {_slider("pjp-h", "<span id='pjp-height'>提升高度</span>", "pjp-hv", f"{h_v:.1f} m", 5, 45, hi, "调整提升高度或下落高度 h")}
  <button type="button" id="pjp-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="readout lk-kpi-bar">
  <span class="pill lk-kpi" id="pjp-k1">拉力 F = 25.0 N</span>
  <span class="pill lk-kpi" id="pjp-k2">绳端移动 s = nh = 7.5 m</span>
  <span class="pill lk-kpi" id="pjp-k3">有用功 W_有 = 150 J</span>
  <span class="pill lk-kpi" id="pjp-k4">机械效率 η = 80.0%</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="滑轮组有效绳段计数、斜面效率与滚摆机械能条图">
      <title>机械功、滑轮组绕线绳段数 n 与动能势能实时转化条形图</title>
      <desc>左侧展示滑轮绕线/斜面/滚摆装置受力与运动，右侧展示有用功、额外功与机械能实时柱状分布</desc>
      {_defs_4layer_extra("pjp", 640, 400)}
      <g data-s="1">
        <rect x="28" y="24" width="356" height="350" rx="10" fill="url(#pjp-wash-i)" stroke="var(--border)"/>
        <line id="pjp-beam" x1="70" y1="54" x2="340" y2="54" stroke="var(--border-bright)" stroke-width="3"/>
        <g id="pjp-rig"></g>
        <text class="ve-el lk-halo" id="pjp-rig-lbl" x="206" y="358" text-anchor="middle">有效承重绳段 n = 3</text>
      </g>
      <g data-s="2">
        <rect x="404" y="24" width="208" height="350" rx="10" fill="var(--surface)" stroke="var(--border-bright)" stroke-width="1.2"/>
        <text class="th" x="508" y="54" text-anchor="middle">能量分布 / J</text>
        <line x1="430" y1="296" x2="590" y2="296" stroke="var(--border-bright)" stroke-width="1.2"/>
        <rect id="pjp-bar1" x="438" y="130" width="36" height="166" rx="4" fill="var(--info)"/>
        <rect id="pjp-bar2" x="490" y="110" width="36" height="186" rx="4" fill="var(--accent)"/>
        <rect id="pjp-bar3" x="542" y="236" width="36" height="60" rx="4" fill="var(--text-2)"/>
        {''.join(f'<text class="ts" id="pjp-val{i}" x="{456+i*52}" y="95" text-anchor="middle">0</text>' for i in range(3))}
        <text class="ts" id="pjp-bl1" x="456" y="318" text-anchor="middle">有用</text>
        <text class="ts" id="pjp-bl2" x="508" y="318" text-anchor="middle">总功</text>
        <text class="ts" id="pjp-bl3" x="560" y="318" text-anchor="middle">额外</text>
        <text class="ve-el" id="pjp-eta" x="508" y="354" text-anchor="middle">机械效率 η = 80.0%</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span><span id="pjp-explain">忽略绳重和摩擦。匀速提升时，承重绳段共同承担物重和动架重。</span></figcaption>
  <ol class="ve-cap">
    <li>绳长不变。动架升高 h 时，自由端下移 nh，拉力等于物重与动架重之和除以 n。提升动架也要做功。</li>
    <li>斜面长为高度的两倍。沿斜面向上匀速拉动时，输入功等于物体增加的重力势能和克服摩擦做的功之和。摩擦很大时未必省力。</li>
    <li>滚摆从静止开始下降，最低点为零势能面。指定减少的势能中有一部分转化为内能，其余转化为平动与转动动能。改变损耗比例，比较三项之和。</li>
  </ol>
</figure>"""
    js = _JS_SEG_HELPER + _PULLEY_RIG_JS + """
(function(){
  function el(k){return document.getElementById('pjp-'+k);}
  function txt(k,v){el(k).textContent=v;}
  function val(v){return Number(v.toFixed(2));}
  var g=el('rig');
  function add(tag,at){
    var e=document.createElementNS(g.namespaceURI||'',tag);
    for(var a in at)e.setAttribute(a,at[a]);
    g.appendChild(e);return e;
  }
  function upd(){
    var mode=_gs('pjp-mode','pulley'),wheel=mode==='pulley',roll=mode==='pendulum';
    var n=Math.round(+el('n').value),go=+el('go').value,gp=+el('gp').value,h=+el('h').value/10;
    el('n').disabled=!wheel;
    txt('nv',wheel?n:labText('仅滑轮组', 'Pulleys only'));txt('gov',go+' N');txt('gpv',gp+(roll?'%':' N'));txt('hv',h.toFixed(1)+' m');
    txt('param',wheel?labText('动架重', 'Moving block weight'):roll?labText('损耗比例', 'Loss fraction'):labText('滑动摩擦力', 'Kinetic friction'));txt('height',roll?labText('下降距离', 'Drop height'):labText('提升高度', 'Lift height'));
    el('beam').style.display=wheel||roll?'inline':'none';
    while(g.firstChild)g.removeChild(g.firstChild);
    var useful,total,loss,source,eff,dist,force;
    if(roll){
      source=go*4.5;loss=go*h*gp/100;useful=go*h-loss;total=go*(4.5-h);
      eff=100*(useful+total)/source;
      var y=87+h*46;
      [164,216].forEach(function(x){add('line',{x1:x,y1:54,x2:x,y2:y,stroke:'var(--text-2)','stroke-width':2});});
      add('circle',{cx:190,cy:y,r:26,fill:'var(--accent-dim)',stroke:'var(--accent)','stroke-width':2.2});
      add('line',{x1:190,y1:y,x2:190+24*Math.sin(h*46/26),y2:y-24*Math.cos(h*46/26),stroke:'var(--accent)','stroke-width':3});
      add('circle',{cx:190,cy:y,r:4,fill:'var(--text)'});
      txt('rig-lbl',labText('滚摆下降 ', 'Wheel descent ')+h.toFixed(1)+' m');
      txt('explain',labText('初始势能 ', 'Initial PE ')+val(source)+labText(' J。损耗取减少的重力势能的 ', ' J. Fraction of released potential energy lost ')+gp+labText('%，不计绳重。', '%. Ignore rope weight.'));
    }else{
      useful=go*h;loss=(wheel?gp:2*gp)*h;total=useful+loss;
      source=total;dist=h*(wheel?n:2);force=total/dist;eff=100*useful/total;
      if(wheel){
        drawRig(g,n,206,144,9*h,go+' N','pjp-ah-a');txt('rig-lbl',labText('承重 ', 'Supports ')+n+labText(' 段 · 绳端向下', ' strands · Pull down'));
        txt('explain',labText('忽略绳重和摩擦。物体、动架同步匀速升高，额外功用于提升动架。', 'Ignore rope weight and friction. Load and moving block rise together at constant speed. The extra work lifts the block.'));
      }else{
        var dx=28*h*Math.sqrt(3),dy=28*h,x=95+dx,y=292-dy;
        add('polygon',{points:[95,292,x,292,x,y].join(' '),fill:'var(--surface)',stroke:'var(--text-2)','stroke-width':2});
        var tr='rotate(-30 '+x+' '+y+')';
        add('rect',{x:x-30,y:y-24,width:30,height:24,rx:2,fill:'var(--accent-dim)',stroke:'var(--accent)','stroke-width':2,transform:tr});
        add('line',{x1:x,y1:y-12,x2:x+43,y2:y-12,transform:tr,stroke:'var(--accent)','stroke-width':2.3,'marker-end':'url(#pjp-ah-a)'});
        txt('rig-lbl',labText('斜面长 ', 'Ramp length ')+val(dist)+labText(' m · 高 ', ' m · rise ')+val(h)+' m');
        txt('explain',labText('沿斜面匀速拉动，滑动摩擦力取 ', 'Steady ascent. Kinetic friction ')+gp+labText(' N。', ' N. ')+(force<go?labText('此时比竖直提升省力。', 'The pull is less than the weight.'):force===go?labText('拉力恰好等于物重。', 'The pull equals the weight.'):labText('此时所需拉力大于物重。', 'The pull exceeds the weight.')));
      }
    }
    [useful,total,loss].forEach(function(w,i){
      var bar=el('bar'+(i+1)),height=196*w/source;
      bar.setAttribute('y',296-height);bar.setAttribute('height',height);
      var v=el('val'+i);v.setAttribute('y',286-height);v.textContent=String(+w.toFixed(1));
      txt('bl'+(i+1),(roll?[labText('动能', 'Kinetic'),labText('势能', 'Potential'),labText('损耗', 'Loss')]:[labText('有用功', 'Useful work'),labText('总功', 'Total'),labText('额外功', 'Extra work')])[i]);
    });
    txt('k1',roll?labText('动能 ', 'Kinetic ')+val(useful)+' J':labText('拉力 ', 'Pull ')+val(force)+' N');
    txt('k2',roll?labText('势能 ', 'Potential ')+val(total)+' J':(wheel?labText('绳端移动 ', 'Free end travel '):labText('沿斜面移动 ', 'Ramp travel '))+val(dist)+' m');
    txt('k3',roll?labText('损耗 ', 'Loss ')+val(loss)+' J':labText('有用功 ', 'Useful work ')+val(useful)+' J');
    var pct=(roll?labText('机械能保留 ', 'Mechanical energy retained '):labText('机械效率 ', 'Efficiency '))+eff.toFixed(1)+'%';txt('k4',pct);txt('eta',pct);
  }
  _bs('pjp-mode',upd);
  ['pjp-n','pjp-go','pjp-gp','pjp-h'].forEach(function(id){
    var input=document.getElementById(id);input.addEventListener('input',upd);input.addEventListener('change',upd);
  });
  document.getElementById('pjp-reset').addEventListener('click',function(){
    _ss('pjp-mode','""" + mode + """');el('n').value='""" + str(n_v) + """';el('go').value='""" + str(g_obj) + """';
    el('gp').value='""" + str(g_pul) + """';el('h').value='""" + str(hi) + """';upd();
  });upd();
})();"""
    return _lab_document(
        doc_fn, _LAB_TERMS, params, register="blueprint",
        title="滑轮组、斜面与滚摆",
        subtitle="追踪输入功和能量去向。柱高按本次的总功或初始能量归一。",
        body_html=body,
        script_js=js,
    )


def _build_phys_j_em_motor_generator(
    params: dict[str, Any],
    *,
    doc_fn: Callable[..., str] = _doc,
) -> str:
    mode = str(params.get("mode", "motor")).strip()
    if mode not in ("motor", "generator", "joule"):
        mode = "motor"
    theta_v = _safe_int(params.get("theta"), 45, 0, 360)
    rev_v = _safe_int(params.get("rev"), 0, 0, 1)
    r_v = _safe_int(params.get("r_ohm"), 6, 2, 12)
    body = f"""<section class="ctrl-bar">
  {_seg_group_extra("pje-mode", "选择电磁转换、焦耳热或串联分压实验", [("motor", "电动机·通电受力"), ("generator", "发电机·电磁感应"), ("joule", "焦耳定律双瓶对比"), ("divider", "串联分压")], mode)}
  {_slider("pje-theta", "线圈转角 &theta;", "pje-tv", f"{theta_v}°", 0, 360, theta_v, "旋转矩形线圈角度 theta")}
  {_slider("pje-rev", "反转", "pje-rv", "正向" if rev_v == 0 else "反向", 0, 1, rev_v, "反转电源极性或发电机转向")}
  {_slider("pje-r", "电阻 <i>R</i><sub>2</sub>", "pje-r2v", f"{r_v} Ω", 2, 12, r_v, "调整右侧焦耳热瓶电阻 R2")}
  {_slider("pje-rh", "接入电阻", "pje-rhv", "10 Ω", 0, 20, 10, "改变变阻器接入的阻值")}
  <button type="button" id="pje-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="readout lk-kpi-bar">
  <span class="pill lk-kpi" id="pje-k1">模式: 电动机 (电能→机械能)</span>
  <span class="pill lk-kpi" id="pje-k2">外电路: 直流电源供电</span>
  <span class="pill lk-kpi" id="pje-k3">转角 θ = 45°</span>
  <span class="pill lk-kpi" id="pje-k4">橙色边受力向上</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="电动机通电转动、发电机电磁感应与焦耳定律实验台">
      <title>电动机与发电机结构对比及焦耳定律产热实验台</title>
      <desc>对比有电源电动机与无电源发电机外电路差异，转动线圈观察受力与电流方向周期变化</desc>
      {_defs_4layer_extra("pje", 640, 400)}
      <g id="pje-em-grp" data-s="1">
        <rect x="40" y="92" width="76" height="176" rx="8" fill="url(#pje-wash-a)" stroke="var(--accent)" stroke-width="2"/>
        <text class="t lk-halo" fill="var(--text)" x="78" y="186" text-anchor="middle">N</text>
        <rect x="334" y="92" width="76" height="176" rx="8" fill="url(#pje-wash-i)" stroke="var(--info)" stroke-width="2"/>
        <text class="t lk-halo" fill="var(--text)" x="372" y="186" text-anchor="middle">S</text>
        <line x1="122" y1="130" x2="328" y2="130" stroke="var(--border-bright)" stroke-dasharray="4 3" marker-end="url(#pje-ah-t)"/>
        <line x1="122" y1="180" x2="328" y2="180" stroke="var(--border-bright)" stroke-dasharray="4 3" marker-end="url(#pje-ah-t)"/>
        <line x1="122" y1="230" x2="328" y2="230" stroke="var(--border-bright)" stroke-dasharray="4 3" marker-end="url(#pje-ah-t)"/>
        <line id="pje-coil" x1="167" y1="238" x2="283" y2="122" stroke="var(--text)" stroke-width="3"/>
        <circle cx="225" cy="180" r="4" fill="var(--text)"/>
        <g id="pje-end1" transform="translate(283 122)">
          <line id="pje-f1" x1="0" y1="-14" x2="0" y2="-56" stroke="var(--accent)" stroke-width="2.6" marker-end="url(#pje-ah-a)"/>
          <circle r="12" fill="var(--surface)" stroke="var(--accent)" stroke-width="3"/>
          <path id="pje-dir1" d="M-2 0H2" stroke="var(--accent)" stroke-width="3" stroke-linecap="round"/>
        </g>
        <g id="pje-end2" transform="translate(167 238)">
          <line id="pje-f2" x1="0" y1="14" x2="0" y2="56" stroke="var(--info)" stroke-width="2.6" marker-end="url(#pje-ah-i)"/>
          <circle r="12" fill="var(--surface)" stroke="var(--info)" stroke-width="3"/>
          <path id="pje-dir2" d="M-5 -5L5 5 M-5 5L5 -5" stroke="var(--info)" stroke-width="3" stroke-linecap="round"/>
        </g>
        <text class="ts" x="225" y="341" text-anchor="middle">沿转轴观察 · 箭头示受力</text>
        <text class="ts" x="225" y="371" text-anchor="middle">点向外，叉向内，空圈无电流</text>
        <rect x="434" y="84" width="186" height="244" rx="10" fill="var(--surface)" stroke="var(--border)" stroke-width="1.4"/>
        <text class="th" id="pje-ext-t" x="527" y="114" text-anchor="middle">直流电源</text>
        <text class="ts" x="527" y="148" text-anchor="middle">橙色边的相对电流</text>
        <path d="M485 188 Q527 145 569 188" fill="none" stroke="var(--text-2)" stroke-width="1.8"/>
        <text class="t" x="473" y="207" text-anchor="middle">−</text>
        <text class="t" x="581" y="207" text-anchor="middle">+</text>
        <line id="pje-needle" x1="527" y1="222" x2="560" y2="188" stroke="var(--accent)" stroke-width="3"/>
        <text class="th" id="pje-amp" x="527" y="252" text-anchor="middle">+1.00</text>
        <text class="ts" id="pje-ext-b" x="527" y="294" text-anchor="middle">电能 → 机械能</text>
      </g>
      <g id="pje-j-grp" data-s="2" style="display:none">
        <path d="M130 106H192V132Q236 139 236 176V306Q236 320 222 320H100Q86 320 86 306V176Q86 139 130 132Z" fill="url(#pje-wash-i)" stroke="var(--info)" stroke-width="2"/>
        <path d="M448 106H510V132Q554 139 554 176V306Q554 320 540 320H418Q404 320 404 306V176Q404 139 448 132Z" fill="url(#pje-wash-a)" stroke="var(--accent)" stroke-width="2"/>
        <rect id="pje-t1" x="150" y="240" width="22" height="60" rx="1" fill="var(--info)"/>
        <rect id="pje-t2" x="468" y="210" width="22" height="90" rx="1" fill="var(--accent)"/>
        <text class="t" x="161" y="346" text-anchor="middle">左瓶 R<tspan dy="0.28em" font-size="0.72em">1</tspan><tspan dy="-0.20em"> = 4 Ω</tspan></text>
        <text class="t" id="pje-jr2" x="479" y="346" text-anchor="middle">右瓶 R<tspan dy="0.28em" font-size="0.72em">2</tspan><tspan dy="-0.20em"> = 6 Ω</tspan></text>
        <text class="ve-el lk-halo" id="pje-jq" x="320" y="385" text-anchor="middle">串联电阻的产热比</text>
      </g>
      <g id="pje-divider" data-s="3" style="display:none">
        <path d="M305 88H54V222H123M263 222H355M335 88H586V145M305 62V114M335 75V101" fill="none" stroke="var(--text)" stroke-width="3"/>
        <text class="th" x="274" y="75">+</text><text class="th" x="351" y="75">−</text><text class="th" x="320" y="159" text-anchor="middle">6 V</text>
        <path d="M45 148H63L54 166Z" fill="var(--text)"/><text class="th" x="79" y="162">I</text>
        <rect x="123" y="201" width="140" height="42" fill="url(#pje-wash-i)" stroke="var(--info)" stroke-width="3"/>
        <rect x="355" y="201" width="180" height="42" fill="none" stroke="var(--accent)" stroke-width="3"/>
        <path id="pje-used" stroke="var(--accent)" stroke-width="20" opacity=".65"/>
        <path id="pje-tap" fill="none" stroke="var(--text)" stroke-width="3"/>
        <g class="th" text-anchor="middle"><text x="193" y="271">R₀ = 10 Ω</text><text id="pje-rr" x="445" y="271">R₁ = 10 Ω</text>
          <text id="pje-u0" x="193" y="296"></text><text id="pje-ur" x="445" y="296"></text>
          <text id="pje-q0" x="190" y="367"></text><text id="pje-qr" x="450" y="367"></text></g>
        <rect id="pje-bar0" x="60" y="306" height="18" fill="var(--info)"/><rect id="pje-barr" y="306" height="18" fill="var(--accent)"/>
      </g>
      <text class="th lk-halo" id="pje-top" x="320" y="30" text-anchor="middle">直流电动机 · 换向器</text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span><span id="pje-note">从轴端看，橙色边在正右方时转角为零，向上转为正。电流离开纸面为正。</span></figcaption>
  <ol class="ve-cap">
    <li>电动机采用单线圈、理想换向器和恒定电流大小的模型。在 90°、270° 换向瞬间按断流处理，已转动的线圈靠惯性越过该位置。</li>
    <li>发电机由外力匀速带动，正向为逆时针。回路闭合、总电阻不变，忽略自感。感应电流的磁场力阻碍转动。直流电动机与交流发电机要从能量流向和工作过程区分。</li>
    <li>焦耳热模式下两电阻串联，电流恒为 1 A，通电 10 s。比较等时间的电热量，不把柱高当成实际温度。</li>
  </ol>
</figure>"""
    js = _JS_SEG_HELPER + """
(function(){
  function el(k){return document.getElementById('pje-'+k);}
  function txt(k,v){el(k).textContent=v;}
  function show(k,b){el(k).style.display=b?'inline':'none';}
  function set(k,a,v){el(k).setAttribute(a,v);}
  function upd(){
    var mode=_gs('pje-mode','motor'),motor=mode==='motor',joule=mode==='joule',divider=mode==='divider';
    var th=+el('theta').value,rev=+el('rev').value>=0.5,r=+el('r').value;
    el('theta').disabled=el('rev').disabled=joule||divider;el('r').disabled=!joule;
    txt('tv',th+'°');txt('rv',joule?labText('不适用', 'N/A'):motor?(rev?labText('反接电源', 'Reversed supply'):labText('正接电源', 'Normal supply')):(rev?labText('顺时针', 'Clockwise'):labText('逆时针', 'Counterclockwise')));
    txt('r2v',r+' Ω');
    el('rh').parentElement.style.display=divider?'':'none';el('rh').disabled=!divider;
    ['theta','rev','r'].forEach(function(k){el(k).parentElement.style.display=divider?'none':'';});
    show('divider',divider);show('em-grp',!joule&&!divider);show('j-grp',joule);
    var rh=+el('rh').value,x=355+9*rh,i=6/(10+rh),u=i*10,v=i*rh,portion=520*u/6;
    txt('rhv',rh+' Ω');txt('rr','R₁ = '+rh+' Ω');set('used','d','M355 222H'+x);
    set('tap','d','M586 145H'+x+'V200m-8 -12l8 12 8 -12');
    txt('u0','U₀ = '+u.toFixed(3)+' V');txt('ur','U₁ = '+v.toFixed(3)+' V');
    set('bar0','width',portion);set('barr','x',60+portion);set('barr','width',520-portion);
    txt('q0','Q₀ = '+(u*i*10).toFixed(3)+' J');txt('qr','Q₁ = '+(v*i*10).toFixed(3)+' J');
    if(divider){
      txt('top',labText('串联分压 · 通电十秒','Series circuit · 10 s'));
      txt('k1','I = '+i.toFixed(3)+' A');txt('k2','U₀ = '+u.toFixed(3)+' V');
      txt('k3','U₁ = '+v.toFixed(3)+' V');txt('k4',labText('总功率 ','Input ')+(6*i).toFixed(3)+' W');
      txt('note',labText('电源和导线理想。条带表示发热占比。串联时用该段电压除以该段电阻，或用总电压除以总电阻。并联时分清干路和支路电流。电动机转动做功时，端电压不能全部当成线圈电阻上的电压。算线圈发热要用实际电流。','Ideal supply and wires. The bar compares heat. In series, divide local voltage by local resistance, or total voltage by total resistance. In parallel, distinguish branch and total currents. A motor doing work has more than a resistive voltage drop. Use the actual winding current to find its heating.'));return;
    }
    if(joule){
      txt('top',labText('焦耳定律 · 相同电流与通电时间', 'Joule heating · Same current and time'));txt('jq',labText('右瓶与左瓶产热比 ', 'Heat ratio, right to left ')+(r/4).toFixed(2));
      set('t2','y',300-15*r);set('t2','height',15*r);txt('jr2',labText('右瓶 ', 'Right ')+r+' Ω');
      txt('k1',labText('串联 · 1 A', 'Series · 1 A'));txt('k2',labText('通电 10 s', 'Time 10 s'));txt('k3',labText('左瓶 40 J', 'Left 40 J'));txt('k4',labText('右瓶 ', 'Right ')+10*r+' J');
      txt('note',labText('两柱的高度表示电阻产生的热量。两瓶串联，忽略温度对电阻的影响。', 'Bar heights show heat generated in the two resistors in series. Ignore changes in resistance with temperature.'));return;
    }
    // Field points right. A positive, outward current feels an upward force.
    var angle=th*Math.PI/180,c=Math.cos(angle),s=Math.sin(angle),zero=Math.abs(c)<1e-10;
    var current=zero?0:(rev?-1:1)*(motor?Math.sign(c):-c);
    var dx=75*c,dy=-75*s;
    [1,2].forEach(function(i){
      var sign=i===1?1:-1,x=225+sign*dx,y=180+sign*dy,j=current*sign;
      set('coil','x'+i,x);set('coil','y'+i,y);set('end'+i,'transform','translate('+x+' '+y+')');
      show('dir'+i,!zero);show('f'+i,!zero);
      set('dir'+i,'d',j>0?'M-1 0H1':'M-5 -5L5 5 M-5 5L5 -5');
      var tail=-14*Math.sign(j);set('f'+i,'y1',tail);set('f'+i,'y2',tail-44*j);
    });
    set('needle','x2',527+50*Math.sin(0.9*current));set('needle','y2',222-50*Math.cos(0.9*current));
    txt('amp',(current>0?'+':'')+current.toFixed(3));
    txt('ext-t',motor?labText('直流电源 · 换向器', 'DC · commutator'):labText('闭合电阻回路', 'Closed resistive circuit'));txt('ext-b',motor?labText('电能 → 机械能', 'Electrical → mechanical'):labText('机械能 → 电能', 'Mechanical → electrical'));
    txt('top',motor?labText('电动机 · 磁场对电流的作用', 'Motor · magnetic force'):labText('发电机 · 电磁感应', 'Generator · induction'));
    txt('note',labText('沿转轴看，橙色边在正右方时转角为零，逆时针为正。电流离开纸面为正，表盘以最大电流为 1。', 'The view is along the axis. Zero is on the right and positive rotation is counterclockwise. Current out of the page is positive. The dial uses peak current as one unit.'));
    txt('k1',motor?labText('电动机', 'Motor'):labText('发电机', 'Generator'));txt('k2',labText('转角 ', 'Angle ')+th+'°');
    txt('k3',zero?(motor?labText('换向瞬间断流', 'Open at commutation'):labText('正过中性面，电流为零', 'Zero current at neutral')):(current>0?labText('橙色边受力向上', 'Orange side pushed up'):labText('橙色边受力向下', 'Orange side pushed down')));
    txt('k4',zero?labText('转动效果为零', 'Zero torque'):(motor?labText('驱动方向 ', 'Drive '):labText('阻碍转动，作用方向 ', 'Opposing torque '))+(current*c>0?labText('逆时针', 'Counterclockwise'):labText('顺时针', 'Clockwise')));
  }
  _bs('pje-mode',upd);['pje-theta','pje-rev','pje-r','pje-rh'].forEach(function(id){
    var input=document.getElementById(id);input.addEventListener('input',upd);input.addEventListener('change',upd);
  });
  window.__lkSetParams=function(p){
    if(!p||!Number.isInteger(p.r_rh)||p.r_rh<0||p.r_rh>20||p.fault!=='normal')return;
    _ss('pje-mode','divider');el('rh').value=p.r_rh;el('rh').dispatchEvent(new Event('input',{bubbles:true}));
  };
  document.getElementById('pje-reset').addEventListener('click',function(){el('rh').value=10;_ss('pje-mode','""" + mode + """');el('theta').value='""" + str(theta_v) + """';el('rev').value='""" + str(rev_v) + """';el('r').value='""" + str(r_v) + """';upd();});upd();
})();"""
    return _lab_document(
        doc_fn, _LAB_TERMS, params, register="blueprint",
        title="电动机、发电机与焦耳热",
        subtitle="改变转角，核对磁场、线圈电流和受力。切换到双瓶实验比较电热量。",
        body_html=body,
        script_js=js + _PRESET_READY,
    )


def _build_phys_j_thermal_engine(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "4stroke")
    if mode not in ("4stroke", "efficiency"):
        mode = "4stroke"
    stroke = _safe_int(params.get("stroke", 3), 3, lo=1, hi=4)
    eff_pct = _safe_int(params.get("eff_pct", 35), 35, lo=15, hi=55)
    stroke_names = ("1-吸气冲程", "2-压缩(机→内)", "3-做功(内→机)", "4-排气冲程")
    seg_mode = _seg_group(
        "pte-mode",
        "切换四冲程循环与热机效率分析",
        [("4stroke", "四冲程气缸"), ("efficiency", "热机效率 η")],
        mode,
    )
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  <label for="pte-st">冲程步进: <strong id="pte-sv">{stroke_names[stroke - 1]}</strong>
    <input id="pte-st" class="lk-slider" type="range" min="1" max="4" value="{stroke}" aria-label="切换四冲程" step="1">
  </label>
  <label for="pte-eff">热机效率 η: <strong id="pte-ev">{eff_pct}%</strong>
    <input id="pte-eff" class="lk-slider" type="range" min="15" max="55" value="{eff_pct}" aria-label="调节热机效率百分比">
  </label>
  <button type="button" id="pte-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>当前冲程</span><strong id="pte-k1">{stroke_names[stroke - 1]}</strong></div>
  <div class="lk-kpi"><span>冲程特点</span><strong id="pte-k2">内能 → 机械能</strong></div>
  <div class="lk-kpi"><span><span id="pte-head">循环换算</span></span><strong id="pte-k3">4冲程 = 飞轮2转 = 做功1次</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="内燃机四冲程与热机效率能流图">
      <title>内燃机四冲程原理与热机效率实验台</title>
      <desc>观察单缸四冲程汽油机各冲程的活塞运动方向、气门开闭和同一循环的能量分配</desc>
      {_defs_4layer("pte")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="640" height="400" rx="10" fill="url(#pte-dots)"/>
      <g data-s="1" id="pte-cycle">
        <rect x="92" y="72" width="136" height="196" rx="8" fill="var(--surface)" stroke="var(--text)" stroke-width="2.4"/>
        <rect id="pte-v1" x="116" y="56" width="24" height="16" rx="2" fill="var(--info)"/>
        <rect id="pte-v2" x="180" y="56" width="24" height="16" rx="2" fill="var(--risk)"/>
        <text class="ts lk-halo" x="128" y="46" text-anchor="middle">进气门</text>
        <text class="ts lk-halo" x="192" y="46" text-anchor="middle">排气门</text>
        <circle id="pte-spark" cx="160" cy="96" r="16" fill="var(--warn)" fill-opacity="0"/>
        <rect id="pte-piston" x="98" y="156" width="124" height="34" rx="4" fill="url(#pte-g-acc)" stroke="var(--accent)" stroke-width="2.2"/>
        <line id="pte-motion" x1="255" x2="255" y1="120" y2="210" stroke="var(--info)" stroke-width="2" marker-end="url(#pte-ah-info)"/>
        <line id="pte-rod" x1="160" y1="190" x2="160" y2="294" stroke="var(--text)" stroke-width="4"/>
        <circle cx="160" cy="306" r="32" fill="none" stroke="var(--text)" stroke-width="2.2"/>
        <line id="pte-crank" x1="160" y1="306" x2="160" y2="278" stroke="var(--accent)" stroke-width="3.2" stroke-linecap="round"/>
        <text class="th lk-halo" id="pte-st-svg" x="160" y="366" text-anchor="middle">做功 · 活塞下行</text>
      </g>
      <g data-s="2" id="pte-flow">
        <rect x="296" y="68" width="298" height="248" rx="10" fill="var(--surface)" stroke="var(--border-bright)" stroke-width="1.6"/>
        <text class="th lk-halo" x="445" y="96" text-anchor="middle">热机总燃料放热 Q<tspan dy="0.28em" font-size="0.72em">放</tspan><tspan dy="-0.20em"> = mq (100%)</tspan></text>
        <rect x="322" y="118" width="246" height="28" rx="5" fill="var(--text-2)" fill-opacity="0.16" stroke="var(--text-2)"/>
        <rect id="pte-bar-w" x="322" y="170" width="86" height="26" rx="5" fill="url(#pte-g-ok)" stroke="var(--ok)" stroke-width="1.8"/>
        <text class="ts lk-halo" id="pte-lbl-w" x="322" y="164">有用机械功 W={eff_pct}%</text>
        <rect id="pte-bar-loss" x="322" y="222" width="160" height="26" rx="5" fill="url(#pte-g-acc)" stroke="var(--accent)" stroke-width="1.6"/>
        <text class="ts lk-halo" id="pte-lbl-loss" x="322" y="216">其他能量占比 {100 - eff_pct}%</text>
        <text class="ve-el lk-halo" id="pte-eff-svg" x="445" y="286" text-anchor="middle">η = W<tspan dy="0.28em" font-size="0.72em">有用</tspan><tspan dy="-0.20em">/Q</tspan><tspan dy="0.28em" font-size="0.72em">放</tspan><tspan dy="-0.20em"> = {eff_pct}%</tspan></text>
      </g>
      <text class="ts lk-halo" x="445" y="366" text-anchor="middle">每缸每循环有一次做功冲程</text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>理想化的单缸四冲程汽油机。箭头表示活塞运动方向，进、排气门下移表示开启。右图按燃料完全燃烧放出的热量计算效率。</figcaption>
  <ol class="ve-cap">
    <li>吸气时进气门开，活塞下行。压缩时两门关，活塞上行，混合气体内能增大。压缩末期点火。</li>
    <li>做功时两门关，高温燃气推动活塞下行，亮色表示高温燃气。排气时排气门开，活塞上行。</li>
    <li>每循环曲轴转两圈。若转速是 1200 r/min，每秒转 20 圈，单缸每秒做功 10 次。废气、散热、摩擦等使有用功小于燃料放热量。</li>
  </ol>
</figure>"""
    js = _JS_SEG_HELPER + """
(function(){
  function el(k){return document.getElementById('pte-'+k);}
  function txt(k,v){el(k).textContent=v;}
  function set(k,a,v){el(k).setAttribute(a,v);}
  var names=[labText('吸气', 'Intake'),labText('压缩', 'Compression'),labText('做功', 'Power'),labText('排气', 'Exhaust')];
  var energy=[labText('吸入混合气体', 'Mixture enters'),labText('机械能转为内能', 'Mechanical → internal'),labText('内能转为机械能', 'Internal → mechanical'),labText('排出高温废气', 'Hot gases leave')];
  function upd(){
    var flow=_gs('pte-mode','4stroke')==='efficiency',ef=+el('eff').value;
    var index=Math.min(4,Math.max(1,Math.round(+el('st').value))),i=index-1,down=i%2===0;
    el('st').value=index;
    txt('sv',index+' · '+names[i]);txt('ev',ef+'%');txt('k1',names[i]+labText('冲程', ' stroke'));txt('k2',energy[i]);
    txt('head',flow?labText('每 100 J 放热', 'Per 100 J released'):labText('曲轴两转', 'Two turns'));
    txt('k3',flow?labText('有用功 ', 'Useful work ')+ef+' J':labText('四个冲程 · 做功一次', '4 strokes · 1 power stroke'));
    var angle=(i*180+120)*Math.PI/180,ax=160+28*Math.sin(angle),ay=306-28*Math.cos(angle);
    var py=ay-Math.sqrt(120*120-(ax-160)*(ax-160));
    set('piston','y',py-17);set('rod','y1',py);
    ['rod','crank'].forEach(function(k){set(k,'x2',ax);set(k,'y2',ay);});
    set('motion','y1',down?125:210);set('motion','y2',down?210:125);
    set('v1','y',i===0?76:56);set('v2','y',i===3?76:56);
    set('spark','fill-opacity',i===2?0.8:0);
    txt('st-svg',names[i]+labText(' · 活塞', ' · piston')+(down?labText('下行', ' down'):labText('上行', ' up')));
    set('bar-w','width',246*ef/100);set('bar-loss','width',246*(100-ef)/100);
    txt('lbl-w',labText('有用功占 ', 'Useful ')+ef+'%');txt('lbl-loss',labText('其他能量占 ', 'Other ')+(100-ef)+'%');
    txt('eff-svg',flow?labText('每 100 J 中有用功 ', 'Work per 100 J ')+ef+' J':labText('热机效率 ', 'Efficiency ')+ef+'%');
    set('flow','opacity',flow?1:0.82);set('cycle','opacity',flow?0.76:1);
  }
  _bs('pte-mode',upd);
  ['pte-st','pte-eff'].forEach(function(id){
    var input=document.getElementById(id);input.addEventListener('input',upd);input.addEventListener('change',upd);
  });
  document.getElementById('pte-reset').addEventListener('click',function(){_ss('pte-mode','""" + mode + """');el('st').value='""" + str(stroke) + """';el('eff').value='""" + str(eff_pct) + """';upd();});
  upd();
})();"""
    return _lab_document(
        _doc, _LAB_TERMS, params, register="instrument",
        title="汽油机的四个冲程与效率",
        subtitle="观察气门、活塞和曲轴，再把燃料放热量分为有用功和其他能量。",
        body_html=body,
        script_js=js,
    )
