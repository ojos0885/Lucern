"""High School Physics Batch G6 Kit v2 interactive template builders (5 templates).

Uses the high-school physics controls and document builder from part B.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ..shell import (
    _defs_4layer_extra,
    _safe_float,
    _safe_int,
    _safe_str,
    _seg_group,
)
from .h_phys_b import _experiment

H_PHYS_G6_TEMPLATE_IDS: tuple[str, ...] = (
    "phys_connected_pulley_sys_v1",
    "phys_kinematics_chase_vt_v1",
    "phys_thermo_pv_ideal_gas_v1",
    "phys_modern_photoelectric_v1",
    "phys_wheatstone_halfdeflect_v1",
)
_LAB_TERMS = {
    # phys_connected_pulley_sys_v1
    "连接体与摩擦临界": "Connected bodies and the onset of sliding",
    "从静止释放，取 g = 10 m/s²。静摩擦上限和滑动摩擦力大小均按 μN 计算。": "Release from rest with g = 10 m/s². Both limiting static friction and sliding friction have magnitude μN.",
    "阿特伍德机": "Atwood",
    "斜面定滑轮": "Ramp",
    "板块叠加临界": "Stacked",
    "倾角": "Incline",
    "拉力": "Pull",
    "取临界拉力": "Set limiting pull",
    "重置": "Reset",
    "物体一加速度": "Acceleration of block 1",
    "绳张力或摩擦力": "Tension or friction",
    "运动状态": "Motion",
    "从约束和最大静摩擦力判断运动": "Use the constraint and the static friction limit to predict motion",
    "左侧表示装置和外拉力，右侧两条柱形图表示有符号的加速度。": "The apparatus and applied pull are on the left. Bars on the right show signed accelerations.",
    "标尺": "Scale",
    "加速度的正方向": "Positive acceleration",
    "绳始终拉紧。对 1 取向上或沿斜面向上为正，对 2 取向下为正。叠放时对两物体均取水平向右为正。": "The string stays taut. Take upward or up the ramp as positive for 1 and downward as positive for 2. For stacked blocks take right as positive for both.",
    "轻绳不可伸长，定滑轮质量和摩擦忽略不计。阿特伍德机两端质量相等时静止，张力等于任一物体的重力。": "The light string cannot stretch. The fixed pulley is frictionless and massless. Equal masses on the Atwood machine stay at rest, with tension equal to either weight.",
    "斜面上先假设静止，求出维持静止所需的摩擦力。只有其大小超过最大静摩擦力时才起滑。": "First find the friction needed to keep the block on the slope at rest. Sliding begins only if this exceeds the maximum static friction.",
    "下板与地面光滑。比较整体加速时上块所需的摩擦力与最大静摩擦力，若超过上限，就分别对上下两物体列方程。": "The floor is smooth. Compare the friction needed to accelerate the top block with the board to the maximum static value. If it exceeds the limit, apply Newton’s second law to each body separately.",
    "物体二加速度": "Acceleration of block 2",
    "静摩擦余量": "Static friction margin",
    "选择连接体动力学模型": "Choose a connected-body model",
    "调节物块一质量": "Set mass of block 1",
    "调节物块二质量": "Set mass of block 2",
    "调节摩擦因数": "Set friction coefficient",
    "调节斜面倾角": "Set slope angle",
    "调节下板所受水平力": "Set horizontal force on the board",
    "重置 Reset": "Reset",
    "阿特伍德机、斜面定滑轮和叠加板块": "Atwood machine, ramp with pulley and stacked blocks",
    "沿轻绳追踪张力。若换成固定绳结或刚性支架，图中哪条约束需要重新分析？": "Trace the tension along a light string. Which constraint would change with a fixed knot or a rigid support?",
    "把斜面摩擦调为零，再让两侧沿绳的重力分量相抵。若系统已有速度，下一刻会怎样？": "Set friction to zero and balance the components of weight along the string. What if the system is already moving?",
    "先用小车和悬重的模型比较张力与悬重的重力。在什么条件下能近似用后者表示前者？": "Compare the tension on the incline with the hanging weight. Under what conditions is that weight a good estimate of the tension?",
    "对两个物体分别列式。沿约定正向合力为负时，加速度和速度的符号各能否确定？": "Write one equation per body. If the net force component is negative, what can you infer about the signs of acceleration and velocity?",
    "把竖直绳上的张力看作悬挂式测力计的示数。逐渐改变另一端质量，示数如何跨过重力值？": "Take the tension as a hanging scale reading. Vary the mass at the other end. How does the reading cross the value of the weight?",
    "标出每个物体的正方向。对单个物体和整个系统列式时，哪些力会从方程中消去？": "Mark each positive direction. Which forces cancel when the separate equations are combined?",
    "图中各力对应当前约束。另画一张解除约束后的受力图。若连接件换成完好的轻弹簧，哪些量连续？": "Redraw the forces immediately after a constraint is removed. What remains continuous if the connector is an intact light spring?",
    "从下板受拉、地面光滑开始。试临界拉力两侧的数值。若地面也有摩擦，哪条方程要改？": "Pull the lower board on a smooth floor. Try values on either side of the threshold. Which equation changes if the floor is rough?",
    "观察轻绳两端。若两物体与地球组成系统，绳的两个拉力做功之和是多少？换成单个物体再分析。": "Include both masses and Earth in the system. What is the total work of the two tensions? Now consider just one mass.",
    "先沿不可伸长的绳比较两端速度，再设想一段绳换成弹簧。此时储能最大和速率最大的时刻如何判定？": "Compare speeds along the inextensible string. If a spring replaces part of it, how would you locate maximum stored energy and peak speed?",
    # phys_kinematics_chase_vt_v1
    "追及、刹停与反向运动": "Pursuit, braking and reversal",
    "上图用速度随时间变化的图线表示运动，图下标出纵横轴的正向满刻度。拖动时刻，比较下方两点的位置。": "Read velocity against time. The scales below the graph give the positive limits of the vertical and horizontal axes. Drag the time slider to compare positions.",
    "匀速追加速": "Steady chaser",
    "加速追匀速": "Accelerating chaser",
    "刹停": "Brake",
    "持续反向加速": "Reverse",
    "初速度": "Initial speed",
    "加速度大小": "Acceleration",
    "初距": "Initial gap",
    "时刻": "Time",
    "看速度相等时": "Equal velocities",
    "特征时刻": "Event time",
    "面积": "Area",
    "相遇判据": "Meeting test",
    "共速、相遇和变向": "Equal velocities, meetings and reversal",
    "速度图用虚线标记共速时刻，用实线标记当前时刻。下方用两个点比较位置。": "Dashed vertical marks equal velocities and solid marks the selected time. Compare positions using the two dots below.",
    "速度时间图": "Velocity over time",
    "读图标尺": "Axis limits",
    "有向位置差": "Signed gap",
    "两物体沿平行直线运动，位置相同记一次相遇。": "Bodies move on parallel tracks. They meet at matching positions.",
    "取向右为正。追及时 A 从原点出发，B 在前方。匀速者取设定初速度，加速者从静止开始。两者可以相互超越。": "Take right as positive. A starts at the origin and B ahead. The steady body has the selected speed. The accelerating body starts from rest. Both may pass each other.",
    "橙色阴影的面积表示从开始到共速时两物体的位移差大小。结合初距判断位置关系。速度相等时不一定相遇。": "Orange area gives the magnitude of the displacement difference up to equal velocities. Use the initial gap to decide relative positions. Equal velocities need not mean a meeting.",
    "另两种模式中 B 是固定标线。制动到静止后不再运动。若加速度始终向左，A 会反向运动。轴下蓝色面积对位移贡献为负，对路程贡献为正。": "In the other modes B is a fixed marker. After braking to rest, A stays stopped. Sustained leftward acceleration reverses A. Blue area below the axis counts negatively toward displacement and positively toward distance.",
    "当前位置": "Position now",
    "当前速度和路程": "Velocity and distance now",
    "相遇时刻": "Meeting times",
    "选择追及相遇或刹车陷阱模型": "Choose pursuit, braking or reversal",
    "调节初速度": "Set initial speed",
    "调节加速度大小": "Set acceleration magnitude",
    "调节初始间距": "Set initial gap",
    "改变读图时刻": "Select observation time",
    "追及相遇和制动的速度时间图": "Velocity against time for pursuit and braking",
    "把两车简化为点。分别站在地面和车上，描述前车相对你的位置变化。": "Treat each car as a point. Describe the car ahead first from the ground, then from the other car.",
    "选一段时间，比较速度图的斜率、末点纵坐标和有向面积各表示什么。": "Pick a time interval. What do the slope, final ordinate and signed area of the velocity graph measure?",
    "在加速段取相等的小时间间隔。哪一时刻的速度与这段时间的平均速度相同？": "Choose short equal intervals during acceleration. When does the instantaneous velocity equal the average over one interval?",
    "沿一条斜直线选相邻等时段。用面积读位移，再比较相邻位移之差。": "Read displacements from the areas under a sloping straight line over equal intervals. Compare successive differences.",
    "沿时间轴读初速度和速度变化。怎样用一个矩形和一个三角形求这段的位移？": "Read the initial velocity and its change. How can a rectangle and a triangle give the displacement?",
    "比较等分时间轴与等分图下面积所得的分点。它们在什么条件下重合？": "Halve the time interval, then halve the area under the graph. When do the two divisions coincide?",
    "先找速度降为零的时刻。再比较停车与继续受同向恒力两种模型下的后半段运动。": "Find when velocity reaches zero. Compare stopping there with continuing under the same constant net force.",
    "选反向运动，把向右类比为竖直向上。只比较图线的形状，重力加速度另按题设取值。": "Choose reversal and read rightward as upward. Compare graph shapes only. Use the stated gravity for a vertical throw.",
    "切到反向运动，分开计算横轴两侧的面积。分别怎样合成路程和位移？": "Select reversal. Split the area where the curve crosses zero. How do the two pieces give distance and displacement?",
    "移动时间标记，先找共速时刻。改变初距，看这一时刻两车是否恰好并排。": "Move the time marker to equal speeds. Vary the initial gap and see when the cars are also side by side.",
    "以静止标线为障碍物，先比较制动距离和初距。若停车前还有一段反应时间，怎样修正？": "Use the stationary marker as an obstacle. Compare braking distance with the gap. How would you include reaction time?",
    "用速度图的斜率求单位质量所受合力。若质量加倍，保持同一斜率需要怎样调节合力？": "Read net force per unit mass from the slope. If mass doubles, how should the net force change to keep this slope?",
    "选速度图中的一段，用斜率反求单位质量所受合力。图线出现折点时，哪些量发生了变化？": "Use the slope on one segment to find the net force per unit mass. Which quantities change at a corner of the graph?",
    "由斜率求单位质量所受合力。另画一张光滑斜面的受力图，倾角怎样影响这条斜率？": "Infer force per unit mass from the slope. Draw a separate free-body diagram on a smooth incline. How does its angle affect the slope?",
    # phys_thermo_pv_ideal_gas_v1
    "理想气体的过程与卡诺循环": "Ideal gases and the Carnot cycle",
    "用压强体积图核对体积功，再比较热量、内能与外界做功。蓝色虚线表示初温的等温线。": "Use the pressure-volume plot to find work and compare heat with internal energy change. Dashed blue is the initial isotherm.",
    "等温": "Isothermal",
    "等压": "Isobaric",
    "等容": "Isochoric",
    "绝热": "Adiabatic",
    "卡诺循环": "Carnot",
    "初温": "Initial T",
    "体积比": "Volume ratio",
    "冷热温度比": "Cold/hot T",
    "比值取 1": "Set ratio to 1",
    "内能变化": "Internal energy change",
    "外界的功": "Work on gas",
    "吸热量": "Heat absorbed",
    "理想气体的过程和循环": "Ideal gas processes and cycles",
    "左边阴影表示功的大小，右边柱形从中线向上表示正，向下表示负。": "Left shading shows the magnitude of work. On the right, bars above the baseline are positive and bars below are negative.",
    "压强与体积标尺": "Pressure and volume scales",
    "理想气体过程": "Ideal gas",
    "过程特征": "Process",
    "蓝点为初态，橙点为第一段末态。左上标尺对应纵、横轴的刻度。按人教版的正负号约定，把外界对气体做的功 W 记作输入功 W内，ΔU = W内 + Q。气体对外做功 W外 = −W内。能量柱共用标尺，零线上方为正。": "Blue marks the start and orange the end of the first leg. The upper left scales mark the vertical and horizontal ticks. Following the PEP convention, W is work on the gas and ΔU = W + Q. Work by the gas is Wext = −W. All bars share a scale with positive values above zero.",
    "取 1 mol 单原子理想气体，R 取 8.31 J/(mol·K)，初体积 20 L。ΔU 等于 1.5R 乘温度变化量，Q 为气体吸收的净热量。": "Take 1 mol of a monatomic ideal gas, R = 8.31 J/(mol·K), starting at 20 L. The internal energy change is 1.5R times the temperature change. Q is net heat absorbed.",
    "过程均准静态，只计体积功。等温时内能不变，等容时不做功。可逆绝热时 Q 为零，绝热指数取 5/3。压强用 kPa，体积用 L，面积的单位就是 J。": "All processes are quasistatic and only volume work is counted. Constant temperature gives constant internal energy. Constant volume gives zero work. For reversible adiabatic motion Q is zero and γ is 5/3. One kPa·L equals one joule.",
    "卡诺循环先走高温等温线，再经绝热、低温等温、绝热回到初态。高温段膨胀为热机，压缩则反向运行，净功大小等于围成的面积。": "Start on the hot isotherm. An adiabat, the cold isotherm and another adiabat close the Carnot cycle. Expansion on the hot leg drives an engine. Compression reverses the cycle. The enclosed area measures net work magnitude.",
    "状态": "State",
    "过程数据": "State data",
    "热交换": "Heat transfer",
    "选择理想气体热力学过程": "Choose ideal-gas process",
    "调节热力学温度": "Set absolute temperature",
    "调整所选过程的比值": "Adjust the selected ratio",
    "调整低温与高温之比": "Set the cold-to-hot temperature ratio",
    "气体压强体积图及内能、热和功的有向柱形图": "Pressure and volume with signed energy bars",
    "由一摩尔气体的体积估算平均间距。它能直接代表分子直径吗？再比较单层油膜法依赖的假设。": "Estimate the mean spacing from the volume of a mole of gas. Is it the molecular diameter? Compare the assumptions behind a monolayer estimate.",
    "比较同量理想气体在不同温度下的内能。为什么图上一个确定的温度不能给出每个分子的速率？": "Compare the internal energy of a fixed amount of ideal gas at different temperatures. Why does one temperature not specify each molecular speed?",
    "保持温度和气体的量不变，记录几组绝对压强与体积。实际测量时，连接管的体积应算在哪一项？": "Hold temperature and amount fixed. Record absolute pressure and volume pairs. Where should the connecting tube volume enter the measurements?",
    "依次选择等温、等容和等压。写出各自不变的量，再用同一个状态方程检验初末态。": "Select constant temperature, volume and pressure in turn. List the invariants and check all endpoint pairs with the same equation of state.",
    "选两个状态点，将它们重画在横轴为开尔文温度的图上。原图面积的意义在新图上还成立吗？": "Plot two states again with Kelvin temperature on the horizontal axis. Does the area on this new graph have the original meaning?",
    "图中气体的量固定。遇到充气、漏气，怎样选取气体才能继续使用同一个状态常量？有止挡时在哪里分段？": "The model has a fixed amount of gas. How should the system be chosen during filling or leakage? Where does a piston stop divide a process?",
    "先看固定量气体的等温线。若容器内同时有液体及其饱和蒸气，缓慢改变体积后还能沿这条曲线读压强吗？": "Examine an isotherm for a fixed amount of gas. Could it still give the pressure if liquid and its saturated vapour remained in equilibrium as volume changed?",
    "以外界对气体做功为正。先检验一段过程的能量收支，再选循环，比较净功、净吸热和内能变化。": "Take work on the gas as positive. Check one process first, then select a cycle and compare net work, net heat absorbed and internal energy change.",
    # phys_modern_photoelectric_v1
    "光电效应、氢能级与半衰期": "Photoelectric effect, hydrogen and half-life",
    "比较光子能量与逸出功，辨认能级差，再看衰变概率随时间的变化。": "Compare photon energy to the work function, read energy gaps and follow survival over time.",
    "光电效应": "Photoelectric effect",
    "氢原子能级": "Hydrogen",
    "半衰期": "Half-life",
    "频率": "Frequency",
    "相对光强": "Intensity",
    "取截止频率": "Set threshold",
    "上能级 n": "Upper level n",
    "经过的半衰期数": "Half-lives elapsed",
    "光子能量": "Photon energy",
    "动能": "Kinetic energy",
    "阈值、能级差与衰变统计": "Threshold, energy gaps and decay statistics",
    "光电效应图上直线始于阈值。氢原子谱线按光子能量定位。衰变曲线表示未衰变的概率。": "The energy line starts at threshold. Spectral lines mark photon energies. The decay curve shows survival probability.",
    "阴极": "Cathode",
    "截止频率": "Threshold frequency",
    "当前状态": "Current state",
    "读图时注意横纵轴物理量。": "Check what each axis measures.",
    "金属逸出功取示例值。普通弱光、单光子模型中取 h = 4.136 × 10⁻¹⁵ eV·s。超过阈值后，固定频率和量子效率，饱和光电流随光强成比例变化，最大初动能不变。": "Work functions are illustrative. For weak light use the single-photon model and h = 4.136 × 10⁻¹⁵ eV·s. Above threshold at fixed frequency and quantum efficiency, saturation current scales with intensity and maximum kinetic energy stays unchanged.",
    "按玻尔模型忽略精细结构和选择定则。大量氢原子从同一上能级退激时可以出现多种频率。单个原子一次退激过程最多逐级发出 n−1 个光子。": "Use the Bohr model without fine structure or selection rules. Many atoms starting at the same level can emit a range of frequencies. One atom can emit at most n−1 photons as it steps down.",
    "半衰期描述统计规律。不能预言哪个核会在何时衰变。未衰变核数的期望值可以是小数，实际计数只能是整数。": "Half-life is statistical. It cannot predict a particular decay time. The expected number of surviving nuclei may be fractional, but actual counts are integers.",
    "模型条件": "Assumptions",
    "反例与边界": "Counterexamples and limits",
    "选择近代物理模块": "Choose a modern physics topic",
    "选择金属阴极逸出功": "Choose a cathode work function",
    "调节入射光频率": "Select incident frequency",
    "改变相对光强": "Change relative intensity",
    "调节上能级": "Set upper level",
    "调节衰变时间与半衰期之比": "Set elapsed time in half-lives",
    "光电效应、氢原子跃迁和半衰期曲线": "Photoemission, hydrogen transitions and radioactive decay",
    "改变频率，只读单个光子的能量。频率加倍时能量之比是多少？金属逸出功在后续课程中研究。": "Change frequency and read the energy per photon. What is the ratio if frequency doubles? Work functions are covered later.",
    "固定金属，依次选低于、恰达和超过阈值的频率。各次只改光强，分别记录发射与最大初动能的变化。": "Use one metal. Test frequencies below, at and above threshold. At each frequency vary intensity alone. What changes in emission and maximum kinetic energy?",
    "在有电子逸出时，记录多组频率与遏止电压大小。更换金属再作图，比较两条直线的斜率与截距。": "Where electrons are emitted, plot stopping potential magnitude against frequency. Change the metal and compare slopes and intercepts.",
    "从图中读取光子能量，再推算光子动量。若换成被加速的低速电子，能量与动量的关系还相同吗？": "Read photon energy and infer its momentum. Does a slow accelerated electron obey the same energy-momentum relation?",
    "改变初始能级。比较大量原子可发出的谱线数与一个原子一次退激过程中能发出的最多光子数。": "Change the starting level. Compare possible spectral lines for many atoms with the maximum photons in one cascade of one atom.",
    "比较一个和两个半衰期后的剩余比例。已知母核减少量，能直接确定放出了哪一种粒子吗？": "Compare the surviving fractions after one and two half-lives. Can a decrease in parent count alone identify the emitted particles?",
    "图线只给出衰变的统计规律。要判断一次核反应吸能还是放能，还必须知道哪些反应前后的质量数据？": "The decay law gives statistics only. Which initial and final masses would you need to decide whether one reaction absorbs or releases energy?",
    "由频率读出光子能量，再改变光强。探测器记录到更多信号时，能断言每个光子的能量增大了吗？": "Read photon energy from frequency and vary intensity. Do more recorded signals prove that every photon has more energy?",
    # phys_wheatstone_halfdeflect_v1
    "半偏法、电桥与欧姆表": "Half deflection, Wheatstone bridge and ohmmeter",
    "使用理想电源和导线。改变电阻或接线，核对表针的方向和大小。": "Use ideal leads and source. Change resistance or wiring to check needle direction and deflection.",
    "半偏法": "Half scale",
    "惠斯通电桥": "Bridge",
    "欧姆表": "Ohmmeter",
    "分流电阻": "Shunt",
    "表头内阻": "Meter resistance",
    "断开分流": "Open shunt",
    "反接电源": "Reverse source",
    "调至半偏": "Set half-scale",
    "短接表笔": "Short probes",
    "断开表笔": "Open probes",
    "检流计电流": "Meter current",
    "平衡状态": "Balance",
    "表针位置": "Needle",
    "电流表半偏、电桥平衡和欧姆刻度": "Half deflection, bridge balance and resistance scale",
    "切换模式可比较三种不同的接线。刻度中央分别表示半偏、零电流、欧姆档中值电阻。": "Compare three circuits. Center means half deflection, zero bridge current or the mid-scale resistance.",
    "中值": "Mid-scale",
    "偏转": "Deflection",
    "测量条件": "Measurement",
    "理想电源，导线电阻不计。": "Assume ideal leads and source.",
    "半偏法先断开分流支路，调节串联电阻使表头满偏。再保持串联电阻不变，接入并调节分流电阻至半偏。此时干路电流增大，用分流电阻估计表头内阻会偏小。": "Open the shunt and adjust the series resistor to full scale. Keep it fixed, close the shunt and adjust it to half scale. Total current rises, so the shunt value underestimates the meter resistance.",
    "电桥上两臂均取 100 Ω，桥中检流计内阻 100 Ω。检流计示零时两中点等势，与检流计内阻大小无关。非平衡时要计入检流计分流。": "Both upper arms and the galvanometer are 100 Ω each. At null, the midpoints have equal potential for any finite meter resistance. Away from balance include current through the meter.",
    "欧姆档采用串联模型，R内含表头和调零电阻。短接调零后右端为 0 Ω，左端为无穷大。相同电阻增量在大电阻端对应的角度变化较小。": "The series ohmmeter includes the movement and zero control in its internal resistance. After zeroing with shorted leads, the right end is 0 Ω and the left end is infinite. Equal resistance increments give closer ticks at the high-resistance end.",
    "表头读数": "Meter reading",
    "测量误差": "Measurement error",
    "选择电学实验测电阻模式": "Choose a resistance measurement",
    "调节电阻箱或欧姆表内阻": "Set resistance box or ohmmeter resistance",
    "调节内阻真值或待测电阻": "Set meter resistance or unknown resistance",
    "调节电动势": "Set source emf",
    "半偏法、电桥与欧姆表的接线和表针": "Wiring and meter deflection for three resistance experiments",
    "模拟欧姆挡，比较短接、断开和接入待测电阻的指针位置。测量前被测电路应处于什么状态？": "On the resistance range compare the needle with shorted probes, open probes and a test resistor. How should the circuit be prepared before measurement?",
    "比较表头半偏、电桥平衡和电路断开时的电流。指针回到零位能唯一确定故障位置吗？": "Compare currents at half deflection, at bridge balance and in an open circuit. Can a zero reading alone locate a fault?",
}


def _build_phys_connected_pulley_sys(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "atwood")
    if mode not in ("atwood", "incline_pulley", "stacked"):
        mode = "atwood"
    m1 = _safe_float(params.get("m1"), 3.0, 1.0, 10.0)
    m2 = _safe_float(params.get("m2"), 5.0, 1.0, 10.0)
    mu = _safe_float(params.get("mu"), 0.20, 0.0, 0.60)
    theta = _safe_int(params.get("theta"), 30, lo=15, hi=60)

    seg_mode = _seg_group(
        "cps-mode",
        "选择连接体动力学模型",
        [("atwood", "阿特伍德机"), ("incline_pulley", "斜面定滑轮"), ("stacked", "板块叠加临界")],
        mode,
    )
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  <label for="cps-m1">m₁ <strong id="cps-m1v">{m1:g} kg</strong>
    <input class="lk-slider" id="cps-m1" type="range" min="1" max="10" step="any" value="{m1}" aria-label="调节物块一质量"></label>
  <label for="cps-m2">m₂ <strong id="cps-m2v">{m2:g} kg</strong>
    <input class="lk-slider" id="cps-m2" type="range" min="1" max="10" step="any" value="{m2}" aria-label="调节物块二质量"></label>
  <label id="cps-mu-lbl" for="cps-mu">μ <strong id="cps-muv">{mu:g}</strong>
    <input class="lk-slider" id="cps-mu" type="range" min="0" max="0.6" step="any" value="{mu}" aria-label="调节摩擦因数"></label>
  <label id="cps-th-lbl" for="cps-th">倾角 <strong id="cps-thv">{theta}°</strong>
    <input class="lk-slider" id="cps-th" type="range" min="15" max="60" value="{theta}" aria-label="调节斜面倾角"></label>
  <label id="cps-f-lbl" for="cps-f">拉力 <strong id="cps-fv">30 N</strong>
    <input class="lk-slider" id="cps-f" type="range" min="-120" max="120" step="any" value="30" aria-label="调节下板所受水平力"></label>
  <button type="button" id="cps-limit">取临界拉力</button>
  <button type="button" id="cps-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <span class="lk-kpi" id="cps-k1">物体一加速度</span>
  <span class="lk-kpi" id="cps-k2">绳张力或摩擦力</span>
  <span class="lk-kpi" id="cps-k3">运动状态</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="阿特伍德机、斜面定滑轮和叠加板块">
      <title>从约束和最大静摩擦力判断运动</title>
      <desc>左侧表示装置和外拉力，右侧两条柱形图表示有符号的加速度。</desc>
      {_defs_4layer_extra("cps", 640, 400)}
      <g id="cps-g-sys" data-s="1">
        <polygon id="cps-wedge" points="62,306 246,306 246,199" fill="url(#cps-wash-i)" stroke="var(--text)" stroke-width="2" style="display:none"/>
        <line id="cps-gnd" x1="45" y1="302" x2="342" y2="302" stroke="var(--text)" stroke-width="2" style="display:none"/>
        <circle id="cps-pul" cx="187" cy="96" r="32" fill="var(--surface)" stroke="var(--text)" stroke-width="2.4"/>
        <path id="cps-wrap" d="M155 96 A32 32 0 0 1 219 96" stroke="var(--accent)" fill="none" stroke-width="2.5"/>
        <line id="cps-rp1" x1="155" y1="96" x2="155" y2="182" stroke="var(--accent)" stroke-width="2.5"/>
        <line id="cps-rp2" x1="219" y1="96" x2="219" y2="228" stroke="var(--accent)" stroke-width="2.5"/>
        <rect id="cps-b1" x="132" y="182" width="46" height="38" rx="3" fill="url(#cps-wash-i)" stroke="var(--info)" stroke-width="2"/>
        <rect id="cps-b2" x="196" y="228" width="46" height="38" rx="3" fill="url(#cps-wash-a)" stroke="var(--accent)" stroke-width="2"/>
        <line id="cps-fvec" x1="264" y1="280" x2="322" y2="280" stroke="var(--accent)" stroke-width="3" marker-end="url(#cps-ah-a)" style="display:none"/>
        <text class="th" id="cps-l1" x="155" y="207" text-anchor="middle">1</text>
        <text class="th" id="cps-l2" x="219" y="253" text-anchor="middle">2</text>
      </g>
      <g id="cps-g-iso" data-s="2">
        <path d="M500 105 V263" stroke="var(--text)" stroke-width="1.8" stroke-dasharray="5 4"/>
        <rect id="cps-ba" x="500" y="135" width="25" height="26" fill="var(--info)"/>
        <rect id="cps-bt" x="500" y="210" width="25" height="26" fill="var(--accent)"/>
        <text class="th" x="365" y="154">a₁</text>
        <text class="th" x="365" y="229">a₂</text>
        <text class="ts" x="500" y="90" text-anchor="middle">0</text>
        <text class="ts" id="cps-r3" x="500" y="296" text-anchor="middle">标尺</text>
      </g>
      <g data-s="3">
        <text class="th" id="cps-tit" x="320" y="37" text-anchor="middle">加速度的正方向</text>
        <text class="th" id="cps-foot" x="320" y="370" text-anchor="middle">运动状态</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>绳始终拉紧。对 1 取向上或沿斜面向上为正，对 2 取向下为正。叠放时对两物体均取水平向右为正。</figcaption>
  <ol class="ve-cap">
    <li>轻绳不可伸长，定滑轮质量和摩擦忽略不计。阿特伍德机两端质量相等时静止，张力等于任一物体的重力。</li>
    <li>斜面上先假设静止，求出维持静止所需的摩擦力。只有其大小超过最大静摩擦力时才起滑。</li>
    <li>下板与地面光滑。比较整体加速时上块所需的摩擦力与最大静摩擦力，若超过上限，就分别对上下两物体列方程。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="cps-a2">物体二加速度</span>
  <span class="pill" id="cps-extra">静摩擦余量</span>
</div>"""
    js = """
  var modes=segment('cps-mode',render);
  function render(){
    var id=modes.value(),stack=id==='stacked',slope=id==='incline_pulley',at=id==='atwood';
    var m=val('cps-m1'),n=val('cps-m2'),mu=val('cps-mu'),angle=val('cps-th'),F=val('cps-f');
    var s=Math.sin(angle*Math.PI/180),c=Math.cos(angle*Math.PI/180),N=stack?10*m:10*m*c;
    var drive=stack?F*m/(m+n):10*(n-m*s),fmax=mu*N;
    var slide=!at&&Math.abs(drive)>fmax+1e-10,critical=!at&&!slide&&Math.abs(Math.abs(drive)-fmax)<1e-10;
    var f=at?0:(stack?1:-1)*(slide?Math.sign(drive)*fmax:drive);
    var a=at?10*(n-m)/(m+n):stack?f/m:(drive+f)/(m+n);
    var b=stack?(F-f)/n:a,T=n*(10-b);
    var state=stack?(slide?say('相对滑动','Blocks slip'):F===0?say('静止','At rest'):
      critical?say('恰好不滑','At the slip limit'):say('一起加速','Move together')):
      a>0?say('物体二下降','Block 2 descends'):a<0?say('物体二上升','Block 2 rises'):
      critical&&fmax>0?say('静摩擦达上限','At static limit'):say('静止','At rest');
    txt('cps-m1v',num(m,3)+' kg');txt('cps-m2v',num(n,3)+' kg');txt('cps-muv',num(mu,4));
    txt('cps-thv',angle+'°');txt('cps-fv',num(F,3)+' N');
    show('cps-mu-lbl',!at);show('cps-th-lbl',slope);show('cps-f-lbl',stack);show('cps-limit',stack);
    txt('cps-k1','a₁ = '+num(a,4)+' m/s²');txt('cps-a2','a₂ = '+num(b,4)+' m/s²');
    txt('cps-k2',stack?'f₁ = '+num(f,4)+' N':'T = '+num(T,4)+' N');
    txt('cps-k3',state);txt('cps-foot',state);
    txt('cps-extra',at?'T = m₁(g + a₁) = m₂(g − a₂)':stack?
      say('临界拉力大小 ','Slip threshold ')+num(mu*10*(m+n),4)+' N':
      'f₁ = '+num(f,4)+' N | '+say('最大静摩擦力 ','Static limit ')+num(fmax,4)+' N');
    txt('cps-tit',stack?say('拉下板，向右为正','Pull lower board, right +'):
      slope?say('斜面与定滑轮','Ramp and fixed pulley'):say('阿特伍德机','Atwood machine'));
    show('cps-wedge',slope);show('cps-gnd',stack);show('cps-pul',!stack);show('cps-wrap',!stack);
    show('cps-rp1',!stack);show('cps-rp2',!stack);show('cps-fvec',stack&&F!==0);
    function block(i,x,y,w,h,theta){
      attrs('cps-b'+i,{x:x-w/2,y:y-h/2,width:w,height:h,transform:'rotate('+theta+' '+x+' '+y+')'});
      move('cps-l'+i,x,y+6);
    }
    if(stack){
      block(2,192,280,144,44,0);block(1,192,238,68,40,0);
      var base=F>0?264:120;ln('cps-fvec',base,280,base+Math.sign(F)*61,280);
    }else{
      var px=at?187:62+214*c,py=at?96:306-214*s,r=at?32:18;
      var tx=at?155:px-r*s,ty=at?96:py-r*c;
      attrs('cps-pul',{cx:px,cy:py,r:r});
      draw('cps-wrap','M'+pt(tx,ty)+' A'+pt(r,r)+' 0 0 1 '+pt(px+r,py));
      if(at){
        block(1,155,201,46,38,0);block(2,219,247,46,38,0);
        ln('cps-rp1',155,96,155,182);ln('cps-rp2',219,96,219,228);
      }else{
        attrs('cps-wedge',{points:'62 306 '+pt(px,306)+' '+pt(px,py)});
        block(1,tx-110*c,ty+110*s,54,36,-angle);
        block(2,px+r,295,30,38,0);
        ln('cps-rp1',tx,ty,tx-83*c,ty+83*s);ln('cps-rp2',px+r,py,px+r,276);
      }
    }
    var scale=stack?120:10;
    function bar(k,value){attrs(k,{x:500+Math.min(0,100*value/scale),width:100*Math.abs(value)/scale});}
    bar('cps-ba',a);bar('cps-bt',b);
    txt('cps-r3','±'+scale+' m/s²');
  }
  listen('cps-limit',function(){
    by('cps-f').value=(val('cps-f')<0?-10:10)*val('cps-mu')*(val('cps-m1')+val('cps-m2'));render();
  });
  controls('cps-m1 cps-m2 cps-mu cps-th cps-f','cps-reset',render,modes.reset);
"""
    return _experiment(
        _LAB_TERMS,
        params,
        register="blueprint",
        title="连接体与摩擦临界",
        subtitle="从静止释放，取 g = 10 m/s²。静摩擦上限和滑动摩擦力大小均按 μN 计算。",
        body_html=body,
        script_js=js,
    )


def _build_phys_kinematics_chase_vt(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "chase_const")
    if mode not in ("chase_const", "chase_accel", "brake_trap"):
        mode = "chase_const"
    v0 = _safe_float(params.get("v0"), 12.0, 4.0, 20.0)
    a = _safe_float(params.get("a"), 2.0, 1.0, 6.0)
    d0 = _safe_float(params.get("d0"), 24.0, 10.0, 60.0)

    seg_mode = _seg_group(
        "kcv-mode",
        "选择追及相遇或刹车陷阱模型",
        [
            ("chase_const", "匀速追加速"),
            ("chase_accel", "加速追匀速"),
            ("brake_trap", "刹停"),
            ("reverse", "持续反向加速"),
        ],
        mode,
    )
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  <label for="kcv-v0">初速度 <strong id="kcv-v0v">{v0:g} m/s</strong>
    <input class="lk-slider" id="kcv-v0" type="range" min="4" max="20" step="any" value="{v0}" aria-label="调节初速度"></label>
  <label for="kcv-a">加速度大小 <strong id="kcv-av">{a:g} m/s²</strong>
    <input class="lk-slider" id="kcv-a" type="range" min="1" max="6" step="any" value="{a}" aria-label="调节加速度大小"></label>
  <label for="kcv-d0">初距 <strong id="kcv-d0v">{d0:g} m</strong>
    <input class="lk-slider" id="kcv-d0" type="range" min="10" max="60" step="any" value="{d0}" aria-label="调节初始间距"></label>
  <label for="kcv-t">时刻 <strong id="kcv-tv">t</strong>
    <input class="lk-slider" id="kcv-t" type="range" min="0" max="100" step="any" value="50" aria-label="改变读图时刻"></label>
  <button type="button" id="kcv-equal">看速度相等时</button>
  <button type="button" id="kcv-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <span class="lk-kpi" id="kcv-k1">特征时刻</span>
  <span class="lk-kpi" id="kcv-k2">面积</span>
  <span class="lk-kpi" id="kcv-k3">相遇判据</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="追及相遇和制动的速度时间图">
      <title>共速、相遇和变向</title>
      <desc>速度图用虚线标记共速时刻，用实线标记当前时刻。下方用两个点比较位置。</desc>
      {_defs_4layer_extra("kcv", 640, 400)}
      <g data-s="1">
        <line id="kcv-axis" x1="80" y1="254" x2="570" y2="254" stroke="var(--text)" stroke-width="2" marker-end="url(#kcv-ah-t)"/>
        <line x1="80" y1="258" x2="80" y2="48" stroke="var(--text)" stroke-width="2" marker-end="url(#kcv-ah-t)"/>
        <polygon id="kcv-shade" points="80,254 80,160 310,160" fill="url(#kcv-wash-a)"/>
        <polygon id="kcv-neg" points="310,158 540,158 540,248" fill="url(#kcv-wash-i)"/>
        <line id="kcv-la" x1="80" y1="160" x2="540" y2="160" stroke="var(--accent)" stroke-width="3"/>
        <line id="kcv-lb" x1="80" y1="254" x2="540" y2="66" stroke="var(--info)" stroke-width="3"/>
        <line id="kcv-lstop" x1="310" y1="254" x2="540" y2="254" stroke="var(--accent)" stroke-width="3"/>
        <line id="kcv-teq" x1="310" y1="62" x2="310" y2="254" stroke="var(--ok)" stroke-width="2" stroke-dasharray="5 4"/>
        <line id="kcv-now" x1="248" y1="60" x2="248" y2="254" stroke="var(--text)" stroke-width="1.6"/>
        <circle id="kcv-dot" cx="310" cy="160" r="5" fill="var(--ok)"/>
        <circle id="kcv-mark" cx="248" cy="160" r="4.5" fill="var(--accent)"/>
        <text id="kcv-tit" class="th" x="320" y="30" text-anchor="middle">速度时间图</text>
        <text class="ts" x="22" y="55">v</text>
        <text id="kcv-teql" class="ts" x="320" y="287" text-anchor="middle">读图标尺</text>
        <text id="kcv-ts" class="ts" x="590" y="259">t</text>
        <text id="kcv-0" class="ts" x="55" y="259">0</text>
      </g>
      <g data-s="2">
        <path d="M80 316 H540 M80 348 H540" stroke="var(--text-dim)" stroke-width="2"/>
        <circle id="kcv-ca" cx="260" cy="316" r="8" fill="var(--accent)"/>
        <circle id="kcv-cb" cx="380" cy="348" r="8" fill="var(--info)"/>
        <text class="th" x="47" y="321">A</text>
        <text class="th" x="47" y="353">B</text>
        <text id="kcv-foot" class="ts" x="320" y="384" text-anchor="middle">有向位置差</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span><span id="kcv-lbl">两物体沿平行直线运动，位置相同记一次相遇。</span></figcaption>
  <ol class="ve-cap">
    <li>取向右为正。追及时 A 从原点出发，B 在前方。匀速者取设定初速度，加速者从静止开始。两者可以相互超越。</li>
    <li>橙色阴影的面积表示从开始到共速时两物体的位移差大小。结合初距判断位置关系。速度相等时不一定相遇。</li>
    <li>另两种模式中 B 是固定标线。制动到静止后不再运动。若加速度始终向左，A 会反向运动。轴下蓝色面积对位移贡献为负，对路程贡献为正。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="kcv-rdlbl">当前位置</span>
  <span class="pill" id="kcv-summary">当前速度和路程</span>
  <span class="pill" id="kcv-times">相遇时刻</span>
</div>"""
    js = """
  var modes=segment('kcv-mode',render),fraction=50;
  function render(){
    var md=modes.value(),first=md==='chase_const',second=md==='chase_accel',brake=md==='brake_trap';
    var duo=first||second,reverse=!duo&&!brake;
    var v=val('kcv-v0'),a=val('kcv-a'),d=val('kcv-d0'),eq=v/a,dx=v*eq/2;
    var close=Math.abs(dx-d)<1e-9,exists=dx>d&&!close;
    var root=Math.sqrt(Math.max(0,v*v+2*a*(second?d:-d)));
    var t1=second?(v+root)/a:close?eq:2*d/(v+root),t2=(v+root)/a;
    var end=second?1.12*t1:2*eq,t=val('kcv-t')*end/100,h=brake?Math.min(t,eq):t;
    var x=first?v*t:second?a*t*t/2:h*(v-a*h/2),z=d+(first?a*t*t/2:second?v*t:0);
    var path=reverse&&t>eq?2*dx-x:x,speed=first?v:second?a*t:v-a*h;
    var far=first?d+a*end*end/2:second?a*end*end/2:Math.max(dx,d);
    var max=duo?a*end:v,axis=reverse?160:254;
    function X(time){return 80+460*time/end;}
    function Y(u){return axis-(reverse?94:188)*u/max;}
    fraction=100*eq/end;
    txt('kcv-v0v',num(v,4)+' m/s');txt('kcv-av',num(a,4)+' m/s²');
    txt('kcv-d0v',num(d,4)+' m');txt('kcv-tv',num(t,5)+' s');
    txt('kcv-k1',(duo?say('共速 ','Equal speeds '):say('速度为零 ','Zero speed '))+num(eq,5)+' s');
    txt('kcv-k2',(duo?say('位移差大小 ','Shift difference '):say('最大位移 ','Max displacement '))+num(dx,5)+' m');
    var event=second?say('相遇一次','One meeting'):brake?(exists?say('刹停前越线','Crosses before stop'):
      close?say('停在标线上','Stops on line'):say('停在标线前','Stops short')):
      exists?say('相遇两次','Two meetings'):close?say('恰好相遇一次','One tangency'):say('未相遇','No meeting');
    var msg=second?say('最大间距 ','Largest lead ')+num(d+dx,5)+' m | ':'';
    msg+=second||close||exists?'t = '+num(t1,5)+(!second&&!brake&&exists?', '+num(t2,5):'')+' s':
      say('最小间距 ','Closest gap ')+num(d-dx,5)+' m';
    txt('kcv-k3',event);txt('kcv-times',msg);
    txt('kcv-tit',duo?say('橙线 A，蓝线 B','Orange A, blue B'):
      brake?say('刹停后保持静止','At rest after braking'):say('速度过零后变向','Velocity reverses'));
    txt('kcv-lbl',duo?say('A 和 B 同位置时记为相遇。竖虚线表示共速，竖实线表示当前时刻。','A and B meet when their positions match. Dashed vertical marks equal velocities and solid marks the current time.'):
      say('蓝点 B 标出参考位置，不会阻挡运动。绿色点表示速度首次为零。','Blue B is a fixed reference and cannot block motion. Green marks the first instant at rest.'));
    txt('kcv-teql',num(max,3)+' m/s | '+num(end,3)+' s');
    txt('kcv-rdlbl','xA = '+num(x,5)+' m | xB = '+num(z,5)+' m');
    txt('kcv-summary','vA = '+num(speed,5)+' m/s | '+say('A 路程 ','Distance A ')+num(path,5)+' m');
    txt('kcv-foot','xB − xA = '+num(z-x,5)+' m');
    ln('kcv-axis',80,axis,570,axis);move('kcv-ts',590,axis+5);move('kcv-0',55,axis+5);
    ln('kcv-la',80,Y(second?0:v),X(brake?eq:end),Y(first?v:second?max:brake?0:-v));
    show('kcv-lb',duo);ln('kcv-lb',80,Y(first?0:v),540,Y(first?max:v));
    show('kcv-lstop',brake);ln('kcv-lstop',X(eq),axis,540,axis);
    ln('kcv-teq',X(eq),62,X(eq),254);ln('kcv-now',X(t),62,X(t),254);
    dot('kcv-dot',X(eq),Y(duo?v:0));dot('kcv-mark',X(t),Y(speed));
    attrs('kcv-shade',{points:[pt(80,Y(v)),pt(80,axis),pt(X(eq),Y(duo?v:0))].join(' ')});
    show('kcv-neg',reverse);attrs('kcv-neg',{points:'310 160 540 160 540 254'});
    dot('kcv-ca',80+460*x/far,316);dot('kcv-cb',80+460*z/far,348);
  }
  listen('kcv-equal',function(){by('kcv-t').value=fraction;render();});
  controls('kcv-v0 kcv-a kcv-d0 kcv-t','kcv-reset',render,modes.reset);
"""
    return _experiment(
        _LAB_TERMS,
        params,
        register="instrument",
        title="追及、刹停与反向运动",
        subtitle="上图用速度随时间变化的图线表示运动，图下标出纵横轴的正向满刻度。拖动时刻，比较下方两点的位置。",
        body_html=body,
        script_js=js,
    )


def _build_phys_thermo_pv_ideal_gas(params: dict[str, Any]) -> str:
    process = _safe_str(params.get("process"), "isotherm")
    if process not in ("isotherm", "isobar", "isochore", "adiabatic", "carnot"):
        process = "isotherm"
    t_k = _safe_int(params.get("t_k"), 300, lo=200, hi=600)
    v_ratio = _safe_float(params.get("v_ratio"), 2.0, 0.5, 3.0)

    seg_proc = _seg_group(
        "tpv-proc",
        "选择理想气体热力学过程",
        [
            ("isotherm", "等温"),
            ("isobar", "等压"),
            ("isochore", "等容"),
            ("adiabatic", "绝热"),
            ("carnot", "卡诺循环"),
        ],
        process,
    )
    body = f"""<section class="ctrl-bar">
  {seg_proc}
  <label for="tpv-tk">初温 <strong id="tpv-tv">{t_k} K</strong>
    <input class="lk-slider" id="tpv-tk" type="range" min="200" max="600" value="{t_k}" aria-label="调节热力学温度"></label>
  <label for="tpv-vr"><span id="tpv-r-label">体积比</span> <strong id="tpv-vrv">{v_ratio:g}</strong>
    <input class="lk-slider" id="tpv-vr" type="range" min="0.5" max="3" step="any" value="{v_ratio}" aria-label="调整所选过程的比值"></label>
  <label id="tpv-cold-lbl" for="tpv-cold">冷热温度比 <strong id="tpv-coldv">0.75</strong>
    <input class="lk-slider" id="tpv-cold" type="range" min="60" max="95" value="75" aria-label="调整低温与高温之比"></label>
  <button type="button" id="tpv-one">比值取 1</button>
  <button type="button" id="tpv-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <span class="lk-kpi" id="tpv-k1">内能变化</span>
  <span class="lk-kpi" id="tpv-k2">外界的功</span>
  <span class="lk-kpi" id="tpv-k3">吸热量</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="气体压强体积图及内能、热和功的有向柱形图">
      <title>理想气体的过程和循环</title>
      <desc>左边阴影表示功的大小，右边柱形从中线向上表示正，向下表示负。</desc>
      {_defs_4layer_extra("tpv", 640, 400)}
      <g data-s="1">
        <path d="M62 297 H363 M62 297 V72" stroke="var(--text)" stroke-width="2" fill="none" marker-end="url(#tpv-ah-t)"/>
        <path d="M56 97 H62 M342 297 V303" stroke="var(--text)" stroke-width="2"/>
        <path id="tpv-iso" d="M100 182" fill="none" stroke="var(--info)" stroke-dasharray="5 4" stroke-width="1.5"/>
        <path id="tpv-work" d="M120 297" fill="url(#tpv-wash-a)" stroke="none"/>
        <path id="tpv-path" d="M120 184" fill="none" stroke="var(--accent)" stroke-width="2.7"/>
        <path id="tpv-turn" d="M168 184 H186" stroke="var(--accent)" stroke-width="3" marker-end="url(#tpv-ah-a)"/>
        <circle id="tpv-p1" cx="150" cy="180" r="5" fill="var(--info)"/>
        <circle id="tpv-p2" cx="250" cy="210" r="4" fill="var(--accent)"/>
        <text class="th" x="20" y="85">p</text>
        <text class="th" x="375" y="302">V</text>
        <text class="ts" x="40" y="305">0</text>
        <text class="ts" id="tpv-scale" x="206" y="68" text-anchor="middle">压强与体积标尺</text>
      </g>
      <g data-s="2">
        <path d="M418 182 H613" stroke="var(--text)" stroke-width="1.5"/>
        <rect id="tpv-bu" x="438" y="152" width="32" height="30" fill="var(--info)"/>
        <rect id="tpv-bq" x="500" y="122" width="32" height="60" fill="var(--ok)"/>
        <rect id="tpv-bw" x="562" y="182" width="32" height="30" fill="var(--accent)"/>
        <text class="th" x="454" y="305" text-anchor="middle">ΔU</text>
        <text class="th" x="516" y="305" text-anchor="middle">Q</text>
        <text class="th" x="578" y="305" text-anchor="middle">W</text>
        <text class="th" id="tpv-tit" x="206" y="31" text-anchor="middle">理想气体过程</text>
        <text class="th" id="tpv-elbl" x="516" y="52" text-anchor="middle">ΔU = Q + W</text>
      </g>
      <g data-s="3">
        <text class="th" id="tpv-foot" x="320" y="364" text-anchor="middle">过程特征</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>蓝点为初态，橙点为第一段末态。左上标尺对应纵、横轴的刻度。按人教版的正负号约定，把外界对气体做的功 W 记作输入功 W内，ΔU = W内 + Q。气体对外做功 W外 = −W内。能量柱共用标尺，零线上方为正。</figcaption>
  <ol class="ve-cap">
    <li>取 1 mol 单原子理想气体，R 取 8.31 J/(mol·K)，初体积 20 L。ΔU 等于 1.5R 乘温度变化量，Q 为气体吸收的净热量。</li>
    <li>过程均准静态，只计体积功。等温时内能不变，等容时不做功。可逆绝热时 Q 为零，绝热指数取 5/3。压强用 kPa，体积用 L，面积的单位就是 J。</li>
    <li>卡诺循环先走高温等温线，再经绝热、低温等温、绝热回到初态。高温段膨胀为热机，压缩则反向运行，净功大小等于围成的面积。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="tpv-state">状态</span>
  <span class="pill" id="tpv-result">过程数据</span>
  <span class="pill" id="tpv-flow">热交换</span>
</div>"""
    js = """
  var modes=segment('tpv-proc',render);
  function render(){
    var md=modes.value(),vol=md==='isochore',pres=md==='isobar',adi=md==='adiabatic',loop=md==='carnot';
    var T=val('tpv-tk'),r=val('tpv-vr'),ratio=val('tpv-cold')/100,R=8.31,U=1.5*R;
    var V=20,F=vol?V:V*r,Tb=(pres||vol)?T*r:adi?T*Math.pow(r,-2/3):T;
    var p=R*T/V,b=R*Tb/F,du=U*(Tb-T),hot=R*T*Math.log(r),cold=-ratio*hot;
    var W=vol?0:pres?-p*(F-V):adi?du:loop?-(hot+cold):-hot,Q=adi?0:du-W;
    function joules(x){return (x===0?'0':num(x,4))+' J';}
    txt('tpv-tv',T+' K');txt('tpv-vrv',num(r,5));txt('tpv-coldv',num(ratio,2));
    txt('tpv-r-label',vol?'p₂/p₁':loop?'VB/VA':'V₂/V₁');show('tpv-cold-lbl',loop);
    txt('tpv-k1','ΔU = '+joules(du));txt('tpv-k2','W = '+joules(W));txt('tpv-k3','Q = '+joules(Q));
    txt('tpv-state','A: '+num(p,4)+' kPa, 20 L | B: '+num(b,4)+' kPa, '+num(F,4)+' L, '+num(Tb,4)+' K');
    txt('tpv-result',loop?say('低温 ','Cold ')+num(T*ratio,2)+' K | '+(r===1?
      say('循环退化，无净功','Degenerate, zero net work'):r>1?'η = '+num(100*(1-ratio),2)+'%':
      say('制冷系数 ','COP = ')+num(ratio/(1-ratio),4)):say('气体对外做功 ','Work by gas ')+joules(-W));
    txt('tpv-flow',loop?say('高温段 Q = ','Hot Q = ')+joules(hot)+say(' | 低温段 Q = ',' | Cold Q = ')+joules(cold):
      'ΔT = '+num(Tb-T,4)+' K');
    txt('tpv-foot',loop?(r===1?say('沿原绝热线往返','Adiabatic round trip'):
      r>1?say('顺时针，热机','Clockwise, engine'):say('逆时针，制冷','Counterclockwise, cooling')):
      r===1?say('初末态相同','No state change'):Q>0?say('吸热','Heat in'):Q<0?say('放热','Heat out'):say('绝热','Adiabatic'));
    var scale=Math.max(Math.abs(du),Math.abs(Q),Math.abs(W),1);
    function bar(id,z){attrs(id,{height:88*Math.abs(z)/scale,y:182-88*Math.max(0,z)/scale});}
    bar('tpv-bu',du);bar('tpv-bq',Q);bar('tpv-bw',W);
    var factor=loop?Math.pow(ratio,-1.5):1,xmax=Math.max(V,F)*factor,ymax=Math.max(p,b);
    function X(v){return 62+280*v/xmax;}
    function Y(pressure){return 297-200*pressure/ymax;}
    function point(v,P){return pt(X(v),Y(P));}
    var steps=120,xy=[],base=[];
    function leg(va,vb,pa,k){
      for(var i=0;i<=steps;i++){
        var v=va*Math.pow(vb/va,i/steps);
        xy.push(point(v,pa*Math.pow(va/v,k)));
      }
    }
    if(vol)xy=[point(V,p),point(F,b)];
    else leg(V,F,p,pres?0:adi?5/3:1);
    if(loop){
      leg(F,F*factor,b,5/3);leg(F*factor,V*factor,b*ratio/factor,1);
      leg(V*factor,V,p*ratio/factor,5/3);
    }
    var path='M'+xy.join(' L');
    draw('tpv-path',path);draw('tpv-work',loop?path+' Z':path+' L'+point(F,0)+' L'+point(V,0)+' Z');
    for(var j=0;j<=80;j++){
      var vx=R*T/ymax+(xmax-R*T/ymax)*j/80;base.push(point(vx,R*T/vx));
    }
    draw('tpv-iso','M'+base.join(' L'));
    draw('tpv-turn','M'+(vol?xy[0]:xy[53])+' L'+(vol?xy[1]:xy[67]));
    show('tpv-turn',r!==1);dot('tpv-p1',X(V),Y(p));dot('tpv-p2',X(F),Y(b));
    var label={isotherm:'等温',isobar:'等压',isochore:'等容',adiabatic:'绝热',carnot:'卡诺循环'}[md];
    txt('tpv-tit','p-V 曲线:'+' '+label+(loop?'':' (T₂='+String(+num(Tb,3))+' K)'));
    txt('tpv-elbl','Q = ΔU + W外');
    txt('tpv-scale',num(ymax,2)+' kPa | '+num(xmax,2)+' L');
  }
  listen('tpv-one',function(){by('tpv-vr').value=1;render();});
  controls('tpv-tk tpv-vr tpv-cold','tpv-reset',render,modes.reset);
"""
    return _experiment(
        _LAB_TERMS,
        params,
        register="instrument",
        title="理想气体的过程与卡诺循环",
        subtitle="用压强体积图核对体积功，再比较热量、内能与外界做功。蓝色虚线表示初温的等温线。",
        body_html=body,
        script_js=js,
    )


def _build_phys_modern_photoelectric(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "photoelectric")
    if mode not in ("photoelectric", "bohr", "decay"):
        mode = "photoelectric"
    freq = _safe_float(params.get("freq"), 7.5, 3.0, 12.0)
    metal = _safe_str(params.get("metal"), "Na")
    if metal not in ("Cs", "Na", "Zn", "Pt"):
        metal = "Na"
    n_upper = _safe_int(params.get("n_upper"), 4, lo=2, hi=6)

    seg_mode = _seg_group(
        "mpe-mode",
        "选择近代物理模块",
        [("photoelectric", "光电效应"), ("bohr", "氢原子能级"), ("decay", "半衰期")],
        mode,
    )
    seg_met = _seg_group(
        "mpe-met",
        "选择金属阴极逸出功",
        [
            ("Cs", "Cs (1.9 eV)"),
            ("Na", "Na (2.3 eV)"),
            ("Zn", "Zn (4.3 eV)"),
            ("Pt", "Pt (5.6 eV)"),
        ],
        metal,
    )
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  {seg_met}
  <label id="mpe-f-lbl" for="mpe-freq">频率 <strong id="mpe-fv">{freq:g} × 10¹⁴ Hz</strong>
    <input class="lk-slider" id="mpe-freq" type="range" min="3" max="16" step="any" value="{freq}" aria-label="调节入射光频率"></label>
  <label id="mpe-i-lbl" for="mpe-power">相对光强 <strong id="mpe-iv">1</strong>
    <input class="lk-slider" id="mpe-power" type="range" min="1" max="10" value="1" aria-label="改变相对光强"></label>
  <button type="button" id="mpe-cut">取截止频率</button>
  <label id="mpe-n-lbl" for="mpe-n">上能级 n <strong id="mpe-nv">{n_upper}</strong>
    <input class="lk-slider" id="mpe-n" type="range" min="2" max="6" value="{n_upper}" aria-label="调节上能级"></label>
  <label id="mpe-t-lbl" for="mpe-time">经过的半衰期数 <strong id="mpe-tv">1</strong>
    <input class="lk-slider" id="mpe-time" type="range" min="0" max="6" step="0.01" value="1" aria-label="调节衰变时间与半衰期之比"></label>
  <button type="button" id="mpe-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <span class="lk-kpi" id="mpe-k1">光子能量</span>
  <span class="lk-kpi" id="mpe-k2">动能</span>
  <span class="lk-kpi" id="mpe-k3">状态</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="光电效应、氢原子跃迁和半衰期曲线">
      <title>阈值、能级差与衰变统计</title>
      <desc>光电效应图上直线始于阈值。氢原子谱线按光子能量定位。衰变曲线表示未衰变的概率。</desc>
      {_defs_4layer_extra("mpe", 640, 400)}
      <g id="mpe-g-pe" data-s="1">
        <rect x="54" y="134" width="14" height="140" fill="var(--info)"/>
        <rect x="228" y="134" width="14" height="140" fill="var(--accent)"/>
        <path id="mpe-light" d="M146 84 L68 164" stroke="var(--accent)" stroke-width="3" marker-end="url(#mpe-ah-a)"/>
        <line id="mpe-ej" x1="72" y1="209" x2="218" y2="209" stroke="var(--ok)" stroke-width="3" marker-end="url(#mpe-ah-o)"/>
        <path d="M310 274 H593 M310 274 V83" stroke="var(--text)" stroke-width="2" marker-end="url(#mpe-ah-t)"/>
        <path id="mpe-guide" d="M380 274 L566 122" fill="none" stroke="var(--text-dim)" stroke-dasharray="4 4"/>
        <line id="mpe-ekl" x1="398" y1="274" x2="566" y2="128" stroke="var(--accent)" stroke-width="3"/>
        <line id="mpe-at" x1="430" y1="268" x2="430" y2="281" stroke="var(--text)" stroke-width="2"/>
        <circle id="mpe-pedot" cx="430" cy="246" r="5" fill="var(--ok)"/>
        <text class="ts" x="342" y="73">Eₖ / eV</text>
        <text class="ts" x="482" y="302">ν / (10¹⁴ Hz)</text>
      </g>
      <g id="mpe-g-bohr" data-s="2" style="display:none">
        <path id="mpe-lvls" d="M50 274 H235" stroke="var(--info)" stroke-width="2"/>
        <path id="mpe-trans" d="M155 132 V271" stroke="var(--accent)" stroke-width="2.6" marker-end="url(#mpe-ah-a)"/>
        <path d="M286 266 H595" stroke="var(--text)" stroke-width="2" marker-end="url(#mpe-ah-t)"/>
        <path id="mpe-spec" d="M514 125 V266" stroke="var(--accent)" stroke-width="2"/>
      </g>
      <g id="mpe-g-dec" data-s="3" style="display:none">
        <path d="M66 274 H582 M66 274 V66" stroke="var(--text)" stroke-width="2" marker-end="url(#mpe-ah-t)"/>
        <path d="M66 102 H566 M66 188 H566" stroke="var(--text-dim)" stroke-dasharray="4 5" stroke-width="1.5"/>
        <path id="mpe-decp" d="M66 102 H566" fill="none" stroke="var(--accent)" stroke-width="3"/>
        <circle id="mpe-decdot" cx="149" cy="188" r="5" fill="var(--info)"/>
        <text class="ts" x="41" y="108">1</text>
        <text class="ts" x="24" y="194">1/2</text>
        <text class="ts" x="590" y="279">t/T</text>
      </g>
      <text class="th" id="mpe-tit" x="320" y="37" text-anchor="middle">光电效应</text>
      <text class="ts" id="mpe-llbl" x="146" y="333" text-anchor="middle">阴极</text>
      <text class="ts" id="mpe-rlbl" x="464" y="332" text-anchor="middle">截止频率</text>
      <text class="th" id="mpe-foot" x="320" y="382" text-anchor="middle">当前状态</text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span><span id="mpe-caption">读图时注意横纵轴物理量。</span></figcaption>
  <ol class="ve-cap">
    <li>金属逸出功取示例值。普通弱光、单光子模型中取 h = 4.136 × 10⁻¹⁵ eV·s。超过阈值后，固定频率和量子效率，饱和光电流随光强成比例变化，最大初动能不变。</li>
    <li>按玻尔模型忽略精细结构和选择定则。大量氢原子从同一上能级退激时可以出现多种频率。单个原子一次退激过程最多逐级发出 n−1 个光子。</li>
    <li>半衰期描述统计规律。不能预言哪个核会在何时衰变。未衰变核数的期望值可以是小数，实际计数只能是整数。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="mpe-data">模型条件</span>
  <span class="pill" id="mpe-extra">反例与边界</span>
</div>"""
    js = """
  var modes=segment('mpe-mode',render),metals=segment('mpe-met',render);
  var work={Cs:1.9,Na:2.3,Zn:4.3,Pt:5.6},h=0.4136;
  function photos(){
    var metal=metals.value(),W=work[metal],f=val('mpe-freq'),p=val('mpe-power'),cut=W/h,dE=h*(f-cut);
    var below=dE<-1e-12,above=dE>1e-12,K=above?dE:0;
    txt('mpe-fv',num(f,6)+' × 10¹⁴ Hz');txt('mpe-iv',p);
    txt('mpe-k1','hν = '+num(h*f,6)+' eV');
    txt('mpe-k2',below?say('无逸出电子，带走动能 0.00 eV','No emission, 0.00 eV carried away'):
      say('最大初动能 ','Max K ')+num(K,6)+' eV');
    txt('mpe-k3',below?say('未达阈值','Below threshold'):above?say('发生光电效应','Emission'):say('恰达阈值','At threshold'));
    txt('mpe-tit','Eₖ = hν − W₀');txt('mpe-llbl',metal+'   W₀ = '+W+' eV');
    txt('mpe-rlbl','ν₀ = '+num(cut,4)+' × 10¹⁴ Hz');
    txt('mpe-foot',below?say('无遏止电压读数','No stopping potential'):say('遏止电压 ','Stopping ')+num(K,6)+' V');
    txt('mpe-caption',say('横轴小刻度指当前频率。虚线为其他三种金属的对照。入射箭头粗细表示相对光强。','Tick marks incident frequency. Dashed lines show the other metals. Incident arrow width indicates relative intensity.'));
    txt('mpe-data','hν − W₀ = '+num(dE,6)+' eV');
    txt('mpe-extra',below?say('增强入射光也无单光子发射。','Greater intensity cannot enable single-photon emission.'):
      above?say('与同频单位光强相比，饱和电流倍数 ','Saturation current ratio at this frequency ')+p:
      say('阈值处为初动能趋于零的极限。','The threshold is the zero kinetic energy limit.'));
    function X(n){return 310+16*n;}
    function Y(E){return 274-34*E;}
    var guide=[];
    Object.keys(work).forEach(function(m){
      if(m!==metal)guide.push('M'+pt(X(work[m]/h),274)+' L'+pt(566,Y(16*h-work[m])));
    });
    draw('mpe-guide',guide.join(' '));ln('mpe-ekl',X(cut),274,566,Y(16*h-W));
    ln('mpe-at',X(f),268,X(f),282);
    attrs('mpe-light',{'stroke-width':1.5+p*0.4});show('mpe-ej',above);
    dot('mpe-pedot',X(f),Y(K));show('mpe-pedot',!below);
  }
  function levels(){
    var n=val('mpe-n'),lines=[],bars=[],E=-13.6/(n*n);
    function Y(j){return 277-39*(j-1);}
    for(var j=1;j<=n;j++){
      bars.push('M52 '+Y(j)+' H237');
      for(var k=1;k<j;k++){
        var photon=13.6*(1/(k*k)-1/(j*j));
        lines.push('M'+pt(286+294*photon/13.6,100)+' V266');
      }
    }
    draw('mpe-lvls',bars.join(' '));draw('mpe-spec',lines.join(' '));draw('mpe-trans','M148 '+Y(n)+' V277');
    txt('mpe-nv',n);txt('mpe-k1','E = '+num(E,5)+' eV');
    txt('mpe-k2',say('最大光子能量 ','Max photon energy ')+num(13.6+E,5)+' eV');
    txt('mpe-k3',say('最多 ','Up to ')+lines.length+say(' 种频率',' frequencies'));
    txt('mpe-tit',say('氢原子的退激','Hydrogen emission'));txt('mpe-llbl','n = '+n+' → 1');
    txt('mpe-rlbl','0 — 13.6 eV');txt('mpe-foot','Eₙ = −13.6 eV / n²');
    txt('mpe-caption',say('左侧能级示意不按比例，箭头表示直接回到基态。右侧各谱线按光子能量定位。','Levels at left are schematic. The arrow goes straight to ground. Spectral lines at right use a linear photon energy scale.'));
    txt('mpe-data',say('单个原子最多发出的光子数 ','Max photons per atom ')+(n-1));
    txt('mpe-extra',say('最高两能级间能量差 ','Gap between the top two levels ')+num(E+13.6/((n-1)*(n-1)),5)+' eV');
  }
  function decay(){
    var t=val('mpe-time'),p=Math.pow(0.5,t),path=[];
    function Y(u){return 274-172*u;}
    for(var j=0;j<=120;j++){
      path.push((j?'L':'M')+pt(66+500*j/120,Y(Math.pow(0.5,j/20))));
    }
    draw('mpe-decp',path.join(' '));dot('mpe-decdot',66+500*t/6,Y(p));
    txt('mpe-tv',num(t,2));txt('mpe-k1','t/T = '+num(t,2));
    txt('mpe-k2',say('未衰变 ','Survival ')+num(100*p,4)+'%');
    txt('mpe-k3',say('已衰变 ','Decayed ')+num(100*(1-p),4)+'%');
    txt('mpe-tit',say('核衰变的统计规律','Decay statistics'));
    txt('mpe-llbl','t = 0');txt('mpe-rlbl','t = 6T');txt('mpe-foot',say('每隔一个半衰期概率减半','Survival halves every T'));
    txt('mpe-caption',say('纵轴表示尚未衰变的概率，横轴表示经过的半衰期数。','Vertical axis is survival probability, horizontal axis counts half-lives.'));
    txt('mpe-data',say('初始 16 个核，未衰变数期望值 ','Start with 16, expected survivors ')+num(16*p,5));
    txt('mpe-extra',say('大量同类核的剩余比例接近这一概率。','The surviving fraction in a large sample approaches this probability.'));
  }
  function render(){
    var pe=modes.value()==='photoelectric',bo=modes.value()==='bohr',dc=!pe&&!bo;
    show('mpe-met',pe);show('mpe-f-lbl',pe);show('mpe-i-lbl',pe);show('mpe-cut',pe);
    show('mpe-n-lbl',bo);show('mpe-t-lbl',dc);
    show('mpe-g-pe',pe);show('mpe-g-bohr',bo);show('mpe-g-dec',dc);
    if(pe)photos();else if(bo)levels();else decay();
  }
  listen('mpe-cut',function(){by('mpe-freq').value=work[metals.value()]/h;render();});
  controls('mpe-freq mpe-n mpe-time mpe-power','mpe-reset',render,function(){modes.reset();metals.reset();});
"""
    return _experiment(
        _LAB_TERMS,
        params,
        register="blueprint",
        title="光电效应、氢能级与半衰期",
        subtitle="比较光子能量与逸出功，辨认能级差，再看衰变概率随时间的变化。",
        body_html=body,
        script_js=js,
    )


def _build_phys_wheatstone_halfdeflect(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "half_deflect")
    if mode not in ("half_deflect", "wheatstone", "ohmmeter"):
        mode = "half_deflect"
    r_var = _safe_float(params.get("r_var"), 100.0, 10.0, 200.0)
    r_x = _safe_float(params.get("r_x"), 100.0, 10.0, 200.0)
    e_volt = _safe_float(params.get("e_volt"), 3.0, 1.5, 6.0)

    seg_mode = _seg_group(
        "whd-mode",
        "选择电学实验测电阻模式",
        [("half_deflect", "半偏法"), ("wheatstone", "惠斯通电桥"), ("ohmmeter", "欧姆表")],
        mode,
    )
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  <label for="whd-rv"><span id="whd-label">分流电阻</span> <strong id="whd-rvv">{r_var:g} Ω</strong>
    <input class="lk-slider" id="whd-rv" type="range" min="5" max="200" step="any" value="{r_var}" aria-label="调节电阻箱或欧姆表内阻"></label>
  <label id="whd-x-lbl" for="whd-rx"><span id="whd-x">表头内阻</span> <strong id="whd-rxv">{r_x:g} Ω</strong>
    <input class="lk-slider" id="whd-rx" type="range" min="10" max="200" step="any" value="{r_x}" aria-label="调节内阻真值或待测电阻"></label>
  <label for="whd-ev">E <strong id="whd-evv">{e_volt:g} V</strong>
    <input class="lk-slider" id="whd-ev" type="range" min="1.5" max="6" step="any" value="{e_volt}" aria-label="调节电动势"></label>
  <button type="button" id="whd-open" aria-pressed="false">断开分流</button>
  <button type="button" id="whd-invert" aria-pressed="false">反接电源</button>
  <button type="button" id="whd-tune">调至半偏</button>
  <button type="button" id="whd-short" aria-pressed="false">短接表笔</button>
  <button type="button" id="whd-break" aria-pressed="false">断开表笔</button>
  <button type="button" id="whd-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <span class="lk-kpi" id="whd-k1">检流计电流</span>
  <span class="lk-kpi" id="whd-k2">平衡状态</span>
  <span class="lk-kpi" id="whd-k3">表针位置</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="半偏法、电桥与欧姆表的接线和表针">
      <title>电流表半偏、电桥平衡和欧姆刻度</title>
      <desc>切换模式可比较三种不同的接线。刻度中央分别表示半偏、零电流、欧姆档中值电阻。</desc>
      {_defs_4layer_extra("whd", 640, 400)}
      <g data-s="1" stroke="var(--text)" stroke-width="2.3" fill="none">
        <path d="M58 174 V80 M58 194 V292"/>
        <path id="whd-source" d="M36 174 H80 M47 194 H69"/>
        <path id="whd-wire" d="M58 80 H87 M149 80 H300 M58 292 H300"/>
        <rect id="whd-series" x="87" y="69" width="62" height="22"/>
        <g id="whd-h">
          <path d="M194 80 V165 M194 205 V292 M300 80 V119 M300 150 V176 M300 238 V292"/>
          <rect x="289" y="176" width="22" height="62"/>
          <line id="whd-contact" x1="300" y1="150" x2="300" y2="119"/>
          <path d="M190 80 H198 M190 292 H198" stroke-width="6"/>
        </g>
        <g id="whd-w" style="display:none">
          <path d="M150 80 V103 M150 158 V214 M150 269 V292 M300 80 V103 M300 158 V214 M300 269 V292 M150 185 H205 M245 185 H300"/>
          <path d="M139 103 H161 V158 H139 Z M139 214 H161 V269 H139 Z M289 103 H311 V158 H289 Z M289 214 H311 V269 H289 Z"/>
          <path d="M146 185 H154 M296 185 H304 M146 80 H154 M146 292 H154" stroke-width="6"/>
        </g>
        <g id="whd-o" style="display:none">
          <path d="M300 80 V154 M300 216 V292"/>
          <path id="whd-load" d="M289 154 H311 V216 H289 Z"/>
        </g>
        <circle id="whd-g" cx="194" cy="185" r="20"/>
      </g>
      <g data-s="2">
        <text class="th" x="22" y="187">E</text>
        <text class="th" id="whd-cg" x="194" y="191" text-anchor="middle">G</text>
        <text class="ts" id="whd-c1" x="118" y="58" text-anchor="middle">R₁</text>
        <text class="ts" id="whd-c2" x="268" y="212" text-anchor="end">R′</text>
        <text class="ts" id="whd-a" x="116" y="247" text-anchor="end">R₃</text>
        <text class="ts" id="whd-b" x="270" y="136" text-anchor="end">R₂</text>
      </g>
      <g data-s="3">
        <path d="M382 218 A105 105 0 0 1 592 218" fill="none" stroke="var(--text)" stroke-width="2.4"/>
        <path id="whd-ticks" d="M487 113 V125" stroke="var(--text)" stroke-width="2.2"/>
        <line id="whd-needle" x1="487" y1="218" x2="487" y2="129" stroke="var(--accent)" stroke-width="3"/>
        <circle cx="487" cy="218" r="5" fill="var(--text)"/>
        <text class="ts" id="whd-dlbl" x="487" y="93" text-anchor="middle">中值</text>
        <text class="ts" id="whd-left" x="383" y="247" text-anchor="middle">0</text>
        <text class="ts" id="whd-right" x="591" y="247" text-anchor="middle">1 mA</text>
        <rect id="whd-bar" x="382" y="270" width="105" height="13" fill="var(--info)"/>
        <text class="ts" id="whd-blbl" x="487" y="320" text-anchor="middle">偏转</text>
        <text class="th" id="whd-foot" x="320" y="377" text-anchor="middle">测量条件</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span><span id="whd-caption">理想电源，导线电阻不计。</span></figcaption>
  <ol class="ve-cap">
    <li>半偏法先断开分流支路，调节串联电阻使表头满偏。再保持串联电阻不变，接入并调节分流电阻至半偏。此时干路电流增大，用分流电阻估计表头内阻会偏小。</li>
    <li>电桥上两臂均取 100 Ω，桥中检流计内阻 100 Ω。检流计示零时两中点等势，与检流计内阻大小无关。非平衡时要计入检流计分流。</li>
    <li>欧姆档采用串联模型，R内含表头和调零电阻。短接调零后右端为 0 Ω，左端为无穷大。相同电阻增量在大电阻端对应的角度变化较小。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="whd-obs">表头读数</span>
  <span class="pill" id="whd-measure">测量误差</span>
</div>"""
    js = """
  var modes=segment('whd-mode',render),open=false,invert=false,shorted=false,broken=false;
  function half(r1,rx){return (r1*rx)/(r1+rx);}
  function render(){
    var md=modes.value(),h=md==='half_deflect',w=md==='wheatstone',o=md==='ohmmeter';
    var rv=val('whd-rv'),rx=val('whd-rx'),E=val('whd-ev'),r1=1000*E-rx;
    var frac,I,gx=h?194:w?225:232,gy=o?80:185;
    txt('whd-rvv',num(rv,4)+' Ω');txt('whd-rxv',num(rx,4)+' Ω');txt('whd-evv',num(E,3)+' V');
    txt('whd-label',h?say('分流电阻','Shunt'):w?'R₃':say('内阻','Internal R'));
    txt('whd-x',h?say('表头内阻','Meter R'):'Rₓ');
    show('whd-x-lbl',!o||(!broken&&!shorted));show('whd-tune',!o);show('whd-open',h);
    show('whd-short',o);show('whd-break',o);show('whd-invert',w);
    toggle('whd-open',open);toggle('whd-invert',invert);toggle('whd-short',shorted);toggle('whd-break',broken);
    show('whd-series',!w);attrs('whd-series',{x:h?87:103});
    show('whd-h',h);show('whd-w',w);show('whd-o',o);show('whd-a',w);show('whd-b',w);
    draw('whd-source',w&&invert?'M47 174 H69 M36 194 H80':'M36 174 H80 M47 194 H69');
    draw('whd-wire',h?'M58 80 H87 M149 80 H300 M58 292 H300':w?'M58 80 H300 M58 292 H300':
      'M58 80 H103 M165 80 H212 M252 80 H300 M58 292 H300');
    dot('whd-g',gx,gy);move('whd-cg',gx,gy+6);move('whd-c1',h?118:w?116:134,w?136:58);
    attrs('whd-c1',{'text-anchor':w?'end':'middle'});move('whd-c2',269,h?212:w?247:191);
    txt('whd-c1',o?say('内阻','Rᵢ'):'R₁');txt('whd-c2',h?'R′':w?'Rₓ':broken?'∞':shorted?'0 Ω':'Rₓ');
    if(h){
      var ideal=half(r1,rx),err=100*(ideal/rx-1);
      frac=open?1:((r1+rx)*rv)/(r1*(rv+rx)+rv*rx);I=frac;
      ln('whd-contact',300,150,open?269:300,119);
      txt('whd-tune',say('调至半偏','Set half-scale'));txt('whd-k1','R₁ = '+num(r1,4)+' Ω');
      txt('whd-k2',open?say('满偏','Full scale'):Math.abs(frac-.5)<1e-10?say('半偏','Half scale'):
        frac>.5?say('超过半偏','Above half'):say('低于半偏','Below half'));
      txt('whd-obs',say('干路电流 ','Total ')+num(open?1:I*(1+rx/rv),6)+' mA');
      txt('whd-measure',say('半偏所需分流电阻 ','Required shunt ')+num(ideal,5)+' Ω | '+say('相对误差 ','Bias ')+num(err,5)+'%');
      txt('whd-foot',say('半偏时 R′ 小于表头内阻','At half scale, R′ < meter R'));
      txt('whd-caption',say('表头满偏 1 mA。改变电源或表头时自动重新整定串联电阻，再按当前开关状态计算。','Full scale is 1 mA. Changing the supply or meter recalibrates the series resistance before applying the switch setting.'));
    }else if(w){
      var A=100*rv/(100+rv),B=100*rx/(100+rx),U=(invert?-E:E)*(A-B)/100;
      I=1000*U/(100+A+B);frac=0.5+I/50;
      txt('whd-tune',say('调至平衡','Balance'));txt('whd-k1','R₃ = '+num(rv,4)+' Ω');
      txt('whd-k2',rx===rv?say('精准平衡','Balanced'):say('失衡','Unbalanced'));
      txt('whd-obs',say('两中点开路电压差 ','Open-circuit difference ')+num(U,7)+' V');
      txt('whd-measure','R₁ = R₂ = 100 Ω | Rₓ = '+num(rx,4)+' Ω');
      txt('whd-foot','R₁Rₓ = R₂R₃ ⇔ I = 0');
      txt('whd-caption',say('检流计电流从左到右为正。正接时上端电势高，反接则两中点电势差反号。','Meter current is positive left to right. Reversing the source reverses the midpoint voltage difference.'));
    }else{
      frac=broken?0:shorted?1:rv/(rv+rx);I=1000*E/rv*frac;
      draw('whd-load',shorted?'M300 154 V216':'M289 154 H311 V216 H289 Z');
      show('whd-load',!broken);
      txt('whd-k1',say('中值电阻 ','Mid-scale ')+num(rv,4)+' Ω');
      txt('whd-k2',broken?say('开路','Open'):shorted?say('短接','Short'):'Rₓ = '+num(rx,4)+' Ω');
      txt('whd-obs',say('短接满偏电流 ','Full scale ')+num(1000*E/rv,5)+' mA');
      txt('whd-measure',say('表针偏转 ','Deflection ')+num(frac*100,4)+'%');
      txt('whd-foot',say('左密右疏，中心对应内阻','High Ω ticks bunch at left'));
      txt('whd-caption',say('总内阻和电源共同确定满偏电流。改变二者表示换用相应的已调零表。图上从右向左每格增加一个中值电阻，画到十倍。','Supply and internal resistance set full scale. Changes select a newly zeroed meter. Ticks from the right step by one internal resistance up to ten times that value.'));
    }
    txt('whd-k3','I = '+num(I,7)+' mA');
    txt('whd-dlbl',h?'0.5 mA':w?'0 mA':num(rv,3)+' Ω');
    txt('whd-left',h?'0':w?'−25': '∞');txt('whd-right',h?'1 mA':w?'+25':'0 Ω');
    txt('whd-blbl',w?say('量程 ±25 mA','Range ±25 mA'):say('电流占满偏 ','Scale ')+num(frac*100,3)+'%');
    function dial(r,a){return pt(487-r*Math.cos(Math.PI*a),218-r*Math.sin(Math.PI*a));}
    var ticks=[];
    for(var i=0;i<=10;i++){
      var f=o?1/(1+i):i/10;ticks.push('M'+dial(105,f)+' L'+dial(i%5?97:92,f));
    }
    draw('whd-ticks',ticks.join(' '));ln('whd-needle',487,218,487-89*Math.cos(Math.PI*frac),218-89*Math.sin(Math.PI*frac));
    attrs('whd-bar',{x:w?382+210*Math.min(frac,.5):382,width:210*Math.abs(frac-(w ? 0.5 : 0))});
  }
  listen('whd-open',function(){open=!open;render();});
  listen('whd-invert',function(){invert=!invert;render();});
  listen('whd-short',function(){shorted=!shorted;broken=false;render();});
  listen('whd-break',function(){broken=!broken;shorted=false;render();});
  listen('whd-tune',function(){
    var rx=val('whd-rx');
    by('whd-rv').value=modes.value()==='wheatstone'?rx:half(1000*val('whd-ev')-rx,rx);
    open=false;render();
  });
  controls('whd-rv whd-rx whd-ev','whd-reset',render,function(){
    modes.reset();open=invert=shorted=broken=false;
  });
"""
    return _experiment(
        _LAB_TERMS,
        params,
        register="instrument",
        title="半偏法、电桥与欧姆表",
        subtitle="使用理想电源和导线。改变电阻或接线，核对表针的方向和大小。",
        body_html=body,
        script_js=js,
    )


def build_h_phys_g6_builders() -> dict[str, Callable[[dict[str, Any]], str]]:
    return {
        "phys_connected_pulley_sys_v1": _build_phys_connected_pulley_sys,
        "phys_kinematics_chase_vt_v1": _build_phys_kinematics_chase_vt,
        "phys_thermo_pv_ideal_gas_v1": _build_phys_thermo_pv_ideal_gas,
        "phys_modern_photoelectric_v1": _build_phys_modern_photoelectric,
        "phys_wheatstone_halfdeflect_v1": _build_phys_wheatstone_halfdeflect,
    }


__all__ = ["H_PHYS_G6_TEMPLATE_IDS", "build_h_phys_g6_builders"]
