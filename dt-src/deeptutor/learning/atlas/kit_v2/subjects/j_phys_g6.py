"""Junior High Physics measurement, optics and sound labs.

Pure headless module: imports only stdlib and ``..shell`` craft helpers.
"""

from __future__ import annotations

from collections.abc import Callable
import html
import re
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
    _slider,
)

J_PHYS_G6_TEMPLATE_IDS: tuple[str, ...] = (
    "phys_j_vernier_density_v1",
    "phys_j_sound_oscilloscope_v1",
)


_TOPIC_GUIDES = {
    "在串联模型中比较电源电压与导线上的电压降。把滑动变阻器看成输电线。": "Compare the supply voltage with the drop across the line, modelled here by the variable resistor in series.",
    "从发电机观察能量转化，沿机械能的来源继续追溯。": "Trace the energy supplied to the generator back to the source of mechanical work.",
    "从燃料的能量出发，解释有用功以外的能量去向。": "Start with the energy in the fuel. Where does the energy go besides useful work?",
    "从相同初温开始，区分温度的变化量与末温。": "Start at the same temperature. Distinguish the temperature change from the final temperature.",
    "从路旁和车内分别观察，哪些物体的位置会改变？": "Which positions change as seen from the roadside and from inside the car?",
    "从较大的接入阻值开始，关注电表量程变化。": "Start at high resistance and watch the meter range.",
    "从部分浸入到全部浸入，比较排水量和浮力。": "Compare displaced volume and buoyancy from partial to complete immersion.",
    "从零开始增大推力，观察刚开始滑动前后摩擦力的变化。": "Raise the push from zero. How does friction change at the onset of sliding?",
    "从静止开始改变推力。运动状态怎样变化与哪些力有关？": "Start from rest and vary the push. Which forces determine changes in motion?",
    "保持两瓶通电时间和电流相同，比较放热量。": "Keep time and current equal for both flasks. Compare the heat released.",
    "保持体积不变改变质量，比较物体与水的密度。": "Vary mass at fixed volume. Compare the density with water.",
    "保持基频相同，切换音源，比较一个周期内的波形。": "Switch sources at fixed fundamental frequency. Compare one cycle.",
    "保持定值电阻不变，调节滑片记录三组电流和电压。": "Move the slider with the fixed resistor unchanged. Record three voltage and current pairs.",
    "保持液体不变，只改变测点深度，记录三组读数。": "Use one liquid. Vary only probe depth and record three readings.",
    "保持质量不变，改变排开水的体积，观察密度变化。": "Hold mass fixed and vary displaced volume. Compare densities.",
    "保持质量相同，比较吸收相同热量时两种材料的温升。": "Use equal masses and equal heat input. Compare the temperature rises.",
    "先找电压表两端的节点，比较主电路和电表支路。": "Identify the voltmeter nodes. Compare its branch with the main circuit.",
    "先改变动架重，再改变绳段数，比较效率受哪些量影响。": "Vary the moving block weight, then the strand count. Which changes affect efficiency?",
    "先比较固定电阻的功率。若换成灯丝，还要考虑什么变化？": "Compare power in the fixed resistor. What else can change in a filament?",
    "先用一片透镜作物镜，找出中间像的位置。": "Use one lens as the objective. Locate the intermediate image.",
    "先约定向右为正，再比较水平方向两个力的合力。": "Take right as positive and find the net horizontal force.",
    "先记录主电路电流，再判断各串联元件中的电流。": "Read the loop current. What current passes through each series element?",
    "分别用整条电路和定值电阻两端的数据核算电流。": "Calculate current using the whole loop and then the fixed resistor.",
    "分别记录两个质量，模拟用容器总质量的差求液体质量。": "Simulate two weighings. Subtract the total masses to get the liquid mass.",
    "分别读取两图的纵坐标。曲线下方的面积各有什么意义？": "Read the vertical axes. What does the area under each graph represent?",
    "切到刻度尺估读。先看零点和最小分度，再读木条右端。": "Select the ruler. Check the zero and smallest division before reading the right end.",
    "切到反射与折射实验，改变入射角，比较两侧量角的起点。": "Select reflection and refraction. Vary incidence and identify where angle measurements start.",
    "切到反射与折射，想一想色散还需要知道什么。": "Select reflection and refraction. What more would you need to predict dispersion?",
    "切到反射与折射，更换介质。比较入射光和折射光与法线的夹角。": "Change the medium. Compare each ray angle with the normal.",
    "切到反射与折射，观察法线两侧的光线。再设想镜面转动。": "Inspect the two sides of the normal. Imagine rotating the mirror.",
    "切到天平。比较物体质量改变前后，砝码和游码各怎样读。": "Select the balance. Read the weights and rider before and after changing mass.",
    "切到平面镜，比较像与物体到镜面的距离。": "Select the plane mirror. Compare object and image distances to the mirror.",
    "切换发电机转向，比较电流、受力方向和表针偏转。": "Reverse the generator. Compare current, force and needle deflection.",
    "区分水产生的压强和测点的总压强。": "Distinguish water pressure from the total pressure at the probe.",
    "反接演示线圈，观察正面电流方向和两端磁极。": "Reverse the coil supply. Check the current at the front and the pole at each end.",
    "反接电源，比较线圈两边所受磁场力的方向。": "Reverse the supply and compare magnetic force on both sides of the coil.",
    "取一根等截面水柱，把它的重力分摊到柱底面积上。": "For a water column of uniform section, divide its weight by the base area.",
    "只观察低压模型。实际家庭电路的各用电器要怎样连接？": "Study the low-voltage model only. How are household appliances connected?",
    "同步读取电压和电流，比较元件功率与电源输出功率。": "Read voltage and current together. Compare component power with source power.",
    "图中是静水。比较流动中的压强时还要控制哪些条件？": "The water here is still. What else must be controlled in a moving fluid?",
    "在滑轮组中，拉力、绳端位移、重物位移分别指什么？": "Identify the pull, free end travel and load travel.",
    "对比改变内能的途径。图中加热过程对应哪一种？": "Compare ways of changing internal energy. Which occurs when heating?",
    "对照两种材料的吸热曲线，估计接触后热量传递的方向。": "Use the two curves to predict heat flow if the materials touch.",
    "对照小孔成像，沿光线找出同一介质中的直线传播部分。": "Compare with a pinhole. Identify straight paths in the same medium.",
    "对照打点位置，分段读出相同时间内通过的路程。": "Use the marks to read distances over equal time intervals.",
    "对照斜面和滑轮组，分别找出有用功与额外功。": "Compare the ramp with the pulleys. Identify useful and extra work.",
    "对照正常、断路和短路三个状态，记录两只电表的示数。": "Record both meter readings in normal, open and shorted states.",
    "平视液柱顶端，先确认零刻度，比较零上和零下的读数。": "View the liquid column at eye level. Compare readings above and below zero.",
    "当作用点固定时，怎样改变力的方向才能增大力臂？": "At a fixed point of application, which direction increases the moment arm?",
    "怎样移动物体，才能得到适合投影的像？": "Where should the object be for projection on a screen?",
    "想一想潜水艇如何通过改变自身质量调节浮沉。": "How can a submarine adjust buoyancy relative to weight by changing its mass?",
    "找出冰在熔化时的水平段，再看冰融尽后温度如何变化。": "Find the melting plateau. What happens after all the ice melts?",
    "找出水在自然界中的三种状态，比较各阶段的吸放热。": "Identify three states of water and compare energy transfers.",
    "把光屏当作视网膜。物距不变时，怎样改变会聚程度？": "Use the screen as a retina. At fixed object distance, how can convergence change?",
    "把同一重物提升到同一高度，若用时不同，该怎样比较功率？": "The same load rises to the same height in different times. Compare power.",
    "把定值电阻当作对照，换用小灯泡时需读哪些表？": "Use the fixed resistor as a control. Which readings are needed for a lamp?",
    "把温度调到零摄氏度。单凭温度能判断有多少冰吗？": "Set 0°C. Can temperature alone tell how much ice remains?",
    "把物块密度调到水的密度附近，观察支持力何时出现。": "Vary the density near that of water. When does a support force appear?",
    "把障碍物移远，观察空气中声波传播所用的时间。": "Move the reflector away. How does travel time change?",
    "拖动物体，比较焦点和二倍焦距两侧的成像。": "Compare images on either side of f and 2f.",
    "按比例改变质量和排水体积，比较两组数据的比值。": "Scale mass and displaced volume together. Compare the ratios.",
    "改变初速度，比较相同时间内小车通过的路程。": "Change initial speed. Compare distances over equal times.",
    "改变推力，比较平衡与不平衡状态下的水平合力。": "Change the push. Compare net horizontal force in and out of equilibrium.",
    "改变杠杆右端的力，在等臂情况下找平衡点。": "Change the right force to balance the equal-arm lever.",
    "改变结束时刻，比较全程平均速度和末时刻的速度。": "Vary the end time. Compare average and final speeds.",
    "改变障碍距离，读出一次回声经过的路径和时间。": "Change reflector distance. Trace the echo path and read the round-trip time.",
    "数动架上的绳段，比较绳端位移和重物位移。": "Count the strands supporting the moving block. Compare free end and load travel.",
    "模拟接收位置的声音减弱。保持频率不变，只调小振幅。": "Model weaker sound at the receiver. Reduce amplitude at fixed frequency.",
    "模拟通断电。若线圈用来控制继电器，衔铁会怎样变化？": "Imagine switching the coil on and off. What happens to a relay armature?",
    "每次只改变一个量，比较振幅、频率和波形的变化。": "Change one quantity at a time. Compare amplitude, frequency and waveform.",
    "比较两车的位置，找到间距从减小到零的条件。": "Compare car positions. What must happen for the gap to shrink to zero?",
    "比较同一静止液体的等深处，注意自由液面上方的气压。": "Compare equal depths in a liquid at rest. Check the pressure above the surface.",
    "比较将动和滑动状态，辨认决定摩擦方向的相对运动趋势。": "Compare impending and actual sliding. Which relative motion does friction oppose?",
    "比较推力和摩擦力。测滑动摩擦力还需控制哪种运动状态？": "Compare push and friction. What motion should be maintained to measure sliding friction?",
    "比较液体中不同位置的压强，想一想压力还与什么有关。": "Compare pressure at different points. What else determines the force?",
    "比较液体在沸点以下和沸点时的汽化位置。": "Where does vaporization occur below and at the boiling point?",
    "比较漂浮与沉底时的排水量，检查物块底部是否进水。": "Compare displaced volumes when floating and on the bottom. Can water reach the underside?",
    "比较物体的外形体积和排水体积，想一想进水的影响。": "Compare external volume and displaced volume. What happens if water enters?",
    "比较电动机与电阻发热，指出输入电能的不同去向。": "Compare energy transfers in a motor and a heating resistor.",
    "比较相同电源下串联电阻改变对总功率的影响。": "At fixed supply voltage, how does series resistance affect total power?",
    "比较重力和支持力的方向，各由谁施加？": "Compare weight with the support force. Which object exerts each force?",
    "比较重复计时和单次计时，想一想读错刻度如何处理。": "Compare a single timing with repeated trials. What if the scale was misread?",
    "比较静止时的两对平衡力，找出它们的共同作用对象。": "Find two pairs of balanced forces at rest. Identify the object each pair acts on.",
    "比较频率和周期。图中音源在可听声范围内。": "Compare frequency and period. The source here is audible.",
    "沿图追踪先熔化再汽化的过程，和直接升华比较。": "Trace melting followed by vaporization. Compare direct sublimation.",
    "沿曲线逆向思考，水蒸气液化时向哪里传热？": "Follow the curve backwards. Where does heat go as steam condenses?",
    "沿电压表两端连线，判断所测的是哪一段电压。": "Trace the voltmeter leads. Which voltage does it measure?",
    "沿电源两极追踪闭合电路，区分电流方向和电子移动方向。": "Trace the closed circuit. Compare conventional current with electron drift.",
    "用低压仿真比较不同故障，实际家庭电路不要自行操作。": "Simulate faults only at low voltage. Do not work on household wiring.",
    "用声波的周期与频率作类比，区分声波与电磁波传播条件。": "Compare the period and frequency of waves. Which waves require a medium?",
    "用漂浮物的浸入比例估算密度，再比较完全浸没的情形。": "Estimate density from the submerged fraction. Compare full immersion.",
    "用等臂杠杆作比较。支点偏离杆的重心后还要考虑什么力？": "Compare the equal-arm lever. Which force matters when the pivot is off centre?",
    "看一个标准大气压下水加热时的平台，两端各发生了什么？": "At one standard atmosphere, what happens at the ends of each plateau?",
    "看中间的杠杆，指出支点到力的作用线的垂距。": "On the middle lever, find the perpendicular distance from pivot to line of action.",
    "看清表盘量程，移动滑片，比较指针和数字读数。": "Check the meter range. Move the slider and compare dial and digital readings.",
    "看游码的左边缘，调节质量使游码回到零刻度。": "Use the left edge of the rider. Adjust mass to return the rider to zero.",
    "看绳子的拉力，想象串接测力计后应如何读数。": "Look at rope tension. What would a force meter in series read?",
    "移动水下测点，从自由液面竖直向下量深度。": "Move the probe. Measure depth vertically from the free surface.",
    "移动滑片，检查定值电阻与变阻器两端的电压之和。": "Move the slider. Check the sum of the two voltage drops.",
    "观察接入电阻丝长度的变化，哪些条件保持不变？": "Watch the length of wire in use. Which conditions stay the same?",
    "观察摆球经过不同高度时，两种机械能各怎样变化。": "Track kinetic and gravitational potential energy at different heights.",
    "观察温度变化，想一想怎样用大量分子的热运动解释。": "Observe temperature changes. How do they relate to thermal motion?",
    "观察线圈通电和断电时的磁极变化，指出外部磁场方向。": "Observe the coil poles as power changes. Find the external field direction.",
    "观察车头经过固定位置的时刻。若要让整车通过还要计入什么？": "Time the front of the car passing a point. What else matters for the whole car?",
    "观察量筒的两次示数。物体若没有全浸没会怎样？": "Compare both cylinder readings. What if the object is partly submerged?",
    "读右边的量筒，用水的密度把体积换算成重力。": "Read the cylinder. Use water density and gravity to find the displaced weight.",
    "调节外部电阻，比较定值电阻两端的电压和功率。": "Change external resistance. Compare voltage and power in the fixed resistor.",
    "调节效率，观察每一百焦耳输入能量中有多少转化为有用功。": "Change efficiency. Find the useful work for each 100 J of input.",
    "跟踪两条光线在透镜前后的方向。试试遮住上半片。": "Trace two rays on both sides of the lens. Cover the top half.",
    "跟踪摆球下降时能量柱的变化，找出摩擦耗散的部分。": "Follow the energy bars as the wheel descends. Identify energy lost to friction.",
    "跟踪滑片与固定接线柱之间的电阻丝长度。": "Trace the wire from the slider to the fixed terminal.",
    "辨认箭头方向、长度和作用对象，注意力的比例尺。": "Read force direction, length and object. Check the arrow scale.",
    "选择正常串联。由电源功率估算相同时间内消耗的电能。": "Select normal series operation. Use source power to estimate energy in a fixed time.",
    "选正常串联，调节滑片，检查不同电压下测得的电阻。": "Select series operation. Move the slider and compare resistance at several voltages.",
    "逐个指出图中方块所受各力的施力物体。": "For each force on the block, identify the object exerting it.",
    "逐次切换冲程，对照气门和活塞判断气体对外做功的阶段。": "Step through the strokes. When does the gas do useful work?",
    "逐步改变滑片位置，同时核对电流、电压和允许功率。": "Move the slider in steps. Check current, voltage and allowable power together.",
    "靠近焦点时跟踪像的位置，再遮住上半片。": "Track the image near the focus. Then cover the top half.",
}


_LAB_TERMS = {
    # phys_measure_thermal_lab_v1
    "切换热学测量与相变比热模式": "Choose a temperature, phase or specific heat experiment",
    "调节温度": "Set temperature",
    "重置 Reset": "Reset",
    "零下温度计与晶体熔沸吸热平台": "Read a thermometer below zero and study phase changes",
    "温度计与加热曲线": "Thermometers and heating curves",
    "观察液面，标记熔化和沸腾区间，比较两种材料的温升。": "Read the liquid level, locate the melting and boiling intervals and compare two temperature rises.",
    "温度计读数": "Thermometer",
    "熔沸平台曲线": "Phase changes",
    "比热容 Q=cmΔt": "Specific heat Q=cmΔt",
    "温度": "Temperature",
    "重置": "Reset",
    "读数: -4℃": "Reading −4°C",
    "对照温度刻度": "Read the scale",
    "温度计读数、物态变化熔沸平台与比热容对比": "Temperature, phase changes and specific heat",
    "聚焦零下温度读取方向、晶体熔化与液体沸腾恒温吸热平台及比热容温升斜率": "Read negative temperatures, identify constant-temperature plateaus and compare heating curves.",
    "每小格 5 ℃": "Step 5°C",
    "冰、水和水蒸气": "Ice, water and steam",
    "加热阶段": "Heating stage",
    "熔化": "Melting",
    "沸腾": "Boiling",
    "相变时吸热，温度不变": "Heat in, temperature fixed",
    "相变图按过程分段，横轴不表示各阶段的时长。": "The horizontal axis orders the stages. Segment length does not show duration.",
    "查看要点说明": "Key Takeaways",
    "温度计向上读数增大。液面在零线下方越远，读数越低。左图是示意刻度，面板显示模拟设定值。": "The scale increases upwards. The farther the liquid level is below zero, the lower the reading. The diagram is schematic and the panel shows the selected value.",
    "相变模式取一个标准大气压下的纯水，忽略过冷和过热。选中 0 ℃ 或 100 ℃ 时，图中标出相变过程的一个状态，单凭温度无法判断两相的比例。汽化完毕后水蒸气可继续升温。": "Use pure water at one standard atmosphere. Ignore supercooling and superheating. At 0°C and 100°C the diagram shows one possible state. Temperature alone cannot determine phase fractions. Steam can heat further after boiling ends.",
    "比热容模式将两份质量均为 1 kg 的材料从 −20 ℃ 开始加热，均不发生相变。甲、乙的比热容分别取 2 和 4 kJ/(kg·℃)。比较吸收相同热量时的温升。": "Start with 1 kg of each material at −20°C. Neither changes phase. Their specific heat capacities are 2 and 4 kJ/(kg·°C) for A and B. Compare temperature rises for the same heat input.",
    # phys_optics_wave_bench_v1
    "选择光学实验": "Choose an optics experiment",
    "调整物距 u": "Set object distance u",
    "遮挡上半透镜": "Cover the upper half",
    "凸透镜动态光具座": "Ray tracing for a converging lens",
    "移动入射光，负数切换到法线右侧": "Move the ray. Negative angles put the source to the right of the normal.",
    "选择下方介质": "Choose the lower medium",
    "改变物体到平面镜的垂直距离": "Set the perpendicular distance to the mirror",
    "光从空气射向透明介质或平面镜的光路": "Rays from air to a medium or mirror",
    "光具座、反射与折射": "Lenses, reflection and refraction",
    "移动物体，观察两条光线相交的位置。尝试遮住半片透镜。": "Move the object and find the intersection of two rays. Try covering half the lens.",
    "凸透镜": "Converging lens",
    "反射与折射": "Reflection and refraction",
    "平面镜": "Plane mirror",
    "物距": "Object distance",
    "物距 u / 焦距 f": "Object distance u / focal length f",
    "像距 v": "Image distance v",
    "成像规律": "Image",
    "倒立缩小实像": "Real, inverted, smaller",
    "凸透镜成像光具座": "Converging lens",
    "横轴标出焦点和二倍焦距，实线表示光线，虚线表示反向延长线。遮住镜片上半部，观察下半部透射的光线。": "Marks show f and 2f. Solid lines are rays. Dashed lines extend them backwards. Cover the top half to trace rays through the lower half.",
    "物 · 橙色": "Object · orange",
    "像 · 绿色": "Image · green",
    "薄凸透镜的近轴模型。物在左侧，光向右传播。虚像的像距记负，虚线表示出射光的反向延长线。": "Paraxial model of a thin converging lens. Light travels right. Negative image distance denotes a virtual image. Dashed lines extend the emergent rays backwards.",
    "把物体从两倍焦距外移向焦点。留意像距、像高和倒正如何变化。横纵比例随画面调整，同一帧内分别比较两段距离和两支箭头的高度。": "Move the object from beyond 2f towards the focus. Compare image distance, height and orientation. The axes use different scales. Compare distances and arrow heights within each frame.",
    "物距等于焦距时，同一物点的出射光线互相平行，有限远的光屏接不到清晰像。": "At the focus, rays from a single object point emerge parallel. No screen at a finite distance can form a sharp image.",
    "假设每个物点都有光通过未遮挡部分。遮挡使通过的光减少，成像位置和大小不变。光线和透镜厚度均为示意。": "Assume light from each point passes through the open half. Less light reaches the image, while its size and position stay the same. Rays and lens thickness are schematic.",
    "入射方向:": "Ray direction",
    "水": "Water",
    "玻璃": "Glass",
    "空气": "Air",
    "物距:": "Object distance",
    "入射角": "Incidence",
    "反射角": "Reflection",
    "折射角": "Refraction",
    "界面处的光路和镜像": "Rays at an interface and a mirror image",
    "改变入射方向和下方介质，或改变物体到竖直镜面的距离。": "Change the incident direction or the lower medium. In mirror mode change the distance to the vertical mirror.",
    "法线": "Normal",
    "橙色入射 · 绿色反射 · 蓝色折射": "Orange in · Green reflected · Blue out",
    "物点": "Object",
    "镜面": "Mirror",
    "虚像点": "Image",
    "虚线为反向延长线": "Dashed lines extend rays",
    # phys_j_vernier_density_v1
    "选择测量与密度实验模块": "Choose a measurement",
    "调节物体质量 m": "Set the mass m",
    "调节量筒初体积 V1": "Change the initial cylinder reading V1",
    "调节放入物体后体积 V2": "Change the reading V2 after immersion",
    "移动木条右端，估读到 0.01 cm": "Move the right end of the strip and estimate to 0.01 cm",
    "量筒排水测密度、托盘天平游码读数与刻度尺估读台": "Displacement, balance and ruler readings",
    "量筒、天平与刻度尺": "Measuring cylinder, balance and ruler",
    "先称质量，再比较两次体积读数。换到刻度尺试一试估读。": "Weigh the object and compare cylinder readings. Try estimating between ruler marks.",
    "量筒测密度 ρ=m/V": "Density ρ=m/V",
    "天平游码读数": "Balance and rider",
    "刻度尺估读": "Ruler",
    "物体质量 m:": "Mass m",
    "初液面 V₁:": "Initial V₁",
    "末液面 V₂:": "Final V₂",
    "移动木条右端:": "Move the right end",
    "估读": "Estimate",
    "排开体积 ΔV = 20 cm³": "Displaced ΔV = 20 cm³",
    "密度 ρ = 2.70 g/cm³": "Density ρ = 2.70 g/cm³",
    "沉浮判据: 下沉 (ρ > 1.0)": "Sinks (ρ > 1.0)",
    "质量密度测量与刻度尺估读仪": "Measuring mass, density and length",
    "同步展示量筒凹液面平视与沉浮判据、天平左物右码及游码左侧读数、刻度尺估读到分度值下一位": "Read the bottom of the meniscus at eye level. Compare densities, read the left edge of the rider and estimate between ruler marks.",
    "与水的密度比较": "Compare with water",
    "虚线为水 · 1.00 g/cm³": "Water · 1.00 g/cm³",
    "保持全部浸没": "Fully immersed",
    "左盘 · 物体": "Left · object",
    "右盘 · 砝码 50 g": "Right · weights 50 g",
    "游码左边缘 · 4.0 g": "Rider at 4.0 g",
    "分度值 1 mm": "Division 1 mm",
    "量筒排水法": "Water displacement",
    "平视凹液面最低处": "Read the meniscus at eye level",
    "物体不吸水、不溶解。用细杆帮助圆柱形物体全部浸没，不带气泡，不溢水，忽略细杆排水。圆柱端面用弧线示意。密度按设定值计算，显示位数不代表仪器精度。": "The cylinder does not absorb water or dissolve. Keep it fully submerged with a thin rod. Ignore rod volume, bubbles and spillage. Arcs show the faces. Density uses the inputs. Display precision is independent of instrument precision.",
    "先测干燥物体质量。用两次量筒示数之差求体积。若只让物体漂浮，差值仅表示浸入部分的体积。": "Weigh the dry object first. Subtract the initial reading from the final reading. A floating object displaces only the volume of its submerged part.",
    "本天平左盘放物体，右盘放砝码。标尺局部放大，按游码左边缘读数。平衡时物体质量等于砝码总质量加游码示数。": "Place the object on the left and the weights on the right. On the enlarged scale, read the left edge of the rider. Add this reading to the total mass of the weights at balance.",
    "本刻度尺最小分度为 1 mm，左端对准零线。按题设估读到 0.1 mm，并以厘米记录到小数点后两位。": "Ruler divisions are 1 mm. The left end starts at zero. Estimate to 0.1 mm as specified, then record in centimetres to two decimal places.",
    # phys_j_sound_oscilloscope_v1
    "选择声学示波或回声测距模式": "Choose waveforms or echoes",
    "选择发声乐器音色": "Select an instrument model",
    "调节振幅大小": "Change the amplitude",
    "调节振动频率": "Change the frequency",
    "调节回声测距距离": "Set the distance to the reflector",
    "声波示波器三要素波形图与空气中回声测距": "Display a sound signal and measure distance by echo",
    "声波示波器与回声测距": "Sound waves and echoes",
    "固定时间窗口，比一比波形。切换到回声实验观察声音的往返路程。": "Use a fixed time window to compare waves. Try the echo experiment to trace the round trip.",
    "振幅与频率": "Amplitude and frequency",
    "音色与谐波": "Timbre and harmonics",
    "回声测距 340m/s": "Echo · 340 m/s",
    "音叉模型": "Tuning fork",
    "长笛模型": "Flute",
    "提琴模型": "Violin",
    "相对振幅 A:": "Relative amplitude A",
    "基频 f:": "Fundamental f",
    "障碍距离 d:": "Distance d",
    "相对振幅 1.5": "Relative amplitude 1.5",
    "基频 400 Hz": "Fundamental 400 Hz",
    "回声往返: t = 2.00 s": "Round trip t = 2.00 s",
    "声波示波器三要素与回声测距实验室": "Sound characteristics and echo ranging",
    "横轴表示时间，纵轴表示相对声压。可切换到空气中回声测距。": "Horizontal position represents time. Height represents relative sound pressure. Switch to echo ranging in air.",
    "收发器": "Transceiver",
    "单程 340 m": "One way 340 m",
    "相对声压随时间变化": "Relative pressure over time",
    "横轴时间 · 纵轴相对声压": "Time vs relative pressure",
    "比较同样长的时间内的周期数": "Count cycles in equal intervals",
    "波形取自简化的谐波模型，纵轴按峰值标定。保持接收位置、波形和频率相同，振幅越大，听起来通常越响。": "Harmonic models are scaled to peak amplitude. With receiver position, waveform and frequency fixed, a larger amplitude usually sounds louder.",
    "横轴是同一测点的时间，完整窗口为 10 ms。比较频率时数完整周期，不能在这里量波长。": "The horizontal axis gives 10 ms at one location. Count complete cycles to compare frequency. This graph does not show wavelength.",
    "音色还受起音和衰减等因素影响。比较模型时，蓝虚线为相同基频、相同峰值的正弦参考波，橙线为所选模型。": "Attack and decay also affect timbre. The dashed blue sine has the same fundamental frequency and peak amplitude as the orange model.",
    "收发器和反射面均静止，空气中声速取 340 m/s。经过时间是往返用时。0.1 s 是本例采用的分辨时间估计，实际还与声音的强度和时长等有关。": "The transceiver and reflector are stationary. Sound travels at 340 m/s. Time includes both legs. The 0.1 s threshold is an estimate. Loudness and duration also affect perception.",
}


def _lab_document(
    doc_fn: Callable[..., str],
    labels: dict[str, str],
    params: dict[str, Any],
    *,
    register: str,
    title: str,
    subtitle: str,
    body_html: str,
    script_js: str,
) -> str:
    """Use subject terminology after the host selects the document language."""

    def tag(match: re.Match[str]) -> str:
        head, content = match.groups()
        label = labels.get(html.unescape(content.strip()))
        if not label:
            return match[0]
        attr = ' data-en-label="' + html.escape(label) + '"'
        if head.startswith("<input"):
            return head + "><span" + attr + ">" + content + "</span>"
        return head + attr + ">" + content

    def aria(match: re.Match[str]) -> str:
        label = labels.get(html.unescape(match[1]))
        return match[0] + (' data-en-aria="' + html.escape(label) + '"' if label else "")

    if params.get("subtitle_zh") and params.get("subtitle_zh") != subtitle:
        body_html = f'<p class="kit-model">{html.escape(subtitle)}</p>' + body_html
    body_html = re.sub(
        r'(<span class="fig-n"></span>)([^<>]+)(?=</figcaption>)',
        r"\1<span>\2</span>",
        body_html,
    )
    body_html = re.sub(r"(<[a-zA-Z][^<>]*)>([^<>]+)(?=<)", tag, body_html)
    body_html = re.sub(r' aria-label="([^"]+)"', aria, body_html)
    caption = _TOPIC_GUIDES.get(str(params.get("subtitle_zh") or ""), labels.get(subtitle))
    heading = labels.get(str(params.get("title_zh") or title))
    terms = """var labEnglish = !!(document.documentElement && document.documentElement.lang === 'en');
function labText(zh, en) {return labEnglish ? en : zh;}
document.querySelectorAll('.frame').forEach(function(frame, i) {
  if (!document.createElement || !frame.parentNode || !frame.querySelector('.ve-svg')) return;
  var button = document.createElement('button');
  button.type = 'button';
  button.className = 'lab-zoom';
  button.id = 'lab-zoom-' + i;
  frame.parentNode.insertBefore(button, frame);
  function size(large) {
    frame.classList.toggle('lab-large', large);
    button.setAttribute('aria-pressed', large ? 'true' : 'false');
    button.textContent = large ? (labEnglish ? 'Fit to width' : '适应宽度') :
      (labEnglish ? 'Enlarge and scroll' : '放大图，左右滑动查看');
    if (large) frame.setAttribute('tabindex', '0');
    else { frame.removeAttribute('tabindex'); frame.scrollLeft = 0; }
  }
  button.addEventListener('click', function(){size(!frame.classList.contains('lab-large'));});
  document.querySelectorAll('[data-go="reset"]').forEach(function(b){b.addEventListener('click', function(){size(false);});});
  size(false);
});
if (labEnglish) {
  document.querySelectorAll('[data-en-label]').forEach(function(node) {
    if (!node.firstChild || node.firstChild.nodeType !== 3) {
      node.insertBefore(document.createTextNode(''), node.firstChild);
    }
    node.firstChild.nodeValue = node.getAttribute('data-en-label') + (node.children.length ? ' ' : '');
  });
  document.querySelectorAll('[data-en-aria]').forEach(function(node) {
    node.setAttribute('aria-label', node.getAttribute('data-en-aria'));
  });
"""
    if heading:
        terms += (
            "  document.title = document.querySelector('.kit-head h1').textContent = "
            + _js_str(heading)
            + ";\n"
        )
    if caption:
        terms += "  document.querySelector('.kit-sub').textContent = " + _js_str(caption) + ";\n"
    css = """<style>
.kit-model {font-size:13px;line-height:1.55;margin:0 0 8px;overflow-wrap:anywhere}
.ve-steps {min-width:0;grid-template-columns:minmax(0,1fr)}
.lab-zoom {justify-self:start;background:var(--surface);color:var(--text);border:1px solid var(--border);
  font:inherit;font-size:13px;min-height:36px;padding:6px 12px;border-radius:9px;cursor:pointer}
.lab-zoom[aria-pressed=true] {color:var(--accent);border-color:currentColor}
.frame.lab-large {overflow-x:auto;min-width:0;max-width:100%;overscroll-behavior-x:contain}
.frame.lab-large .ve-svg {min-width:640px;width:135%;max-width:none}
@media (max-width: 480px) {
  .kit-card, .ve-steps {grid-template-columns:minmax(0,1fr)}
  .ctrl-bar label {max-width:100%;flex-wrap:wrap;gap:4px}
  .ctrl-bar .lk-slider {max-width:100%;margin-block:8px}
  .lk-kpi {box-sizing:border-box;max-width:100%;flex-wrap:wrap}
}
</style>"""
    return doc_fn(
        register=register,
        title=title,
        subtitle=subtitle,
        body_html=css + body_html,
        script_js=terms + "}\n" + script_js,
    )


def _build_phys_measure_thermal_lab(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "melting_boiling")
    if mode not in ("thermometer", "melting_boiling", "specific_heat"):
        mode = "melting_boiling"
    temp_c = _safe_int(params.get("temp_c", -4), -4, lo=-20, hi=110)
    seg_mode = _seg_group(
        "pm-mode",
        "切换热学测量与相变比热模式",
        [
            ("thermometer", "温度计读数"),
            ("melting_boiling", "熔沸平台曲线"),
            ("specific_heat", "比热容 Q=cmΔt"),
        ],
        mode,
    )
    disp_init = temp_c
    top_y_init = max(116.0, min(294.0, 260.0 - disp_init * 1.3))
    merc_h_init = max(8.0, 304.0 - top_y_init)
    merc_fill_init = "var(--info)" if disp_init < 0 else "var(--accent)"
    thermo_ticks = "".join(
        f'<line x1="112" y1="{260 - tv * 1.3:.1f}" x2="{120 if tv % 40 == 0 else 117}" y2="{260 - tv * 1.3:.1f}" stroke="var(--text-2)" stroke-width="{1.4 if tv % 40 == 0 else 1.0}"/>'
        + (
            f'<text class="ts lk-halo" x="124" y="{264 - tv * 1.3:.1f}">{tv}℃</text>'
            if tv in (-20, 0, 20, 40, 60, 80, 100)
            else ""
        )
        for tv in range(-20, 111, 5)
    )
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  <label for="pm-temp"><span id="pm-name">温度</span> <strong id="pm-tv">{temp_c}℃</strong>
    <input id="pm-temp" class="lk-slider" type="range" min="-20" max="110" value="{temp_c}" aria-label="调节温度">
  </label>
  <button type="button" id="pm-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar">
  <span class="lk-kpi" id="pm-out">读数: {temp_c}℃</span>
  <span class="lk-kpi" id="pm-phase">对照温度刻度</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="零下温度计与晶体熔沸吸热平台">
      <title>温度计读数、物态变化熔沸平台与比热容对比</title>
      <desc>聚焦零下温度读取方向、晶体熔化与液体沸腾恒温吸热平台及比热容温升斜率</desc>
      {_defs_4layer("pmtl")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="640" height="400" rx="10" fill="url(#pmtl-dots)"/>
      <g data-s="1">
        <rect x="74" y="102" width="38" height="208" rx="14" fill="var(--surface)" stroke="var(--text)" stroke-width="2.2"/>
        <rect id="pm-merc" x="81" y="{top_y_init:.1f}" width="24" height="{merc_h_init:.1f}" rx="0" fill="{merc_fill_init}"/>
        {thermo_ticks}
        <line x1="66" y1="260" x2="122" y2="260" stroke="var(--info)" stroke-width="2.2"/>
        <line id="pm-mline" x1="66" y1="{top_y_init:.1f}" x2="81" y2="{top_y_init:.1f}" stroke="var(--accent)" stroke-width="1.6" stroke-dasharray="2 2"/>
        <text class="ve-el lk-halo" id="pm-t-svg" x="60" y="{top_y_init + 4:.1f}" text-anchor="end">{disp_init}℃</text>
        <text class="ts lk-halo" x="114" y="78" text-anchor="middle">每小格 5 ℃</text>
      </g>
      <g data-s="2">
        <path d="M226 66V306H597" stroke="var(--text-2)" stroke-width="1.6" fill="none"/>
        {"".join(f'<text class="ts" x="216" y="{270 - t * 1.65}" text-anchor="end">{t}</text><path d="M226 {265 - t * 1.65}H584" stroke="var(--border)" stroke-dasharray="4 4"/>' for t in (-20, 0, 50, 100))}
        <text class="ts" x="206" y="55" text-anchor="middle">t / ℃</text>
        <text class="th" id="pm-gtitle" x="425" y="41" text-anchor="middle">冰、水和水蒸气</text>
        <path id="pm-curve" fill="none" stroke="var(--accent)" stroke-width="3" d="M226 298 L280 265 H351 L462 100 H534 L584 83.5"/>
        <path id="pm-curve-alt" fill="none" stroke="var(--info)" stroke-width="2.6" stroke-dasharray="7 5" d="M226 298 L584 190.75" style="display:none"/>
        <circle id="pm-halo" cx="269" cy="272" r="13" fill="url(#pmtl-halo)"/>
        <circle id="pm-dot" cx="269" cy="272" r="6" fill="var(--accent)" stroke="var(--surface)" stroke-width="1.6"/>
        <circle id="pm-alt-dot" cx="226" cy="298" r="6" fill="var(--info)" stroke="var(--surface)" stroke-width="1.6" style="display:none"/>
        <text class="ts" id="pm-axis" x="584" y="331" text-anchor="end">加热阶段</text>
        <text class="ts" id="pm-low" x="310" y="246" text-anchor="middle">熔化</text>
        <text class="ts" id="pm-high" x="499" y="81" text-anchor="middle">沸腾</text>
      </g>
      <g data-s="3">
        <text class="th" id="pm-rule" x="320" y="371" text-anchor="middle">相变时吸热，温度不变</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span><span id="pm-caption">相变图按过程分段，横轴不表示各阶段的时长。</span></figcaption>
  <ol class="ve-cap">
    <li>温度计向上读数增大。液面在零线下方越远，读数越低。左图是示意刻度，面板显示模拟设定值。</li>
    <li>相变模式取一个标准大气压下的纯水，忽略过冷和过热。选中 0 ℃ 或 100 ℃ 时，图中标出相变过程的一个状态，单凭温度无法判断两相的比例。汽化完毕后水蒸气可继续升温。</li>
    <li>比热容模式将两份质量均为 1 kg 的材料从 −20 ℃ 开始加热，均不发生相变。甲、乙的比热容分别取 2 和 4 kJ/(kg·℃)。比较吸收相同热量时的温升。</li>
  </ol>
</figure>"""
    js = (
        _JS_SEG_HELPER
        + """
(function(){
  function el(n){return document.getElementById('pm-'+n);}
  function txt(n,v){el(n).textContent=v;}
  function point(n,x,y){el(n).setAttribute('cx',x);el(n).setAttribute('cy',y);}
  function upd(){
    var mode=_gs('pm-mode','melting_boiling'),t=+el('temp').value,top=260-t*1.3;
    var heat=mode==='specific_heat',read=mode==='thermometer',col=t<0?'var(--info)':'var(--accent)';
    txt('name',heat?labText('甲的温度', 'A temperature'):labText('温度', 'Temperature'));txt('tv',t+' ℃');
    txt('out',(heat?labText('甲 · ', 'A · '):labText('读数 ', 'Reading '))+t+' ℃');
    el('merc').setAttribute('y',top);el('merc').setAttribute('height',304-top);el('merc').setAttribute('fill',col);
    el('mline').setAttribute('y1',top);el('mline').setAttribute('y2',top);el('mline').setAttribute('stroke',col);
    el('t-svg').setAttribute('y',top+4);txt('t-svg',t+'℃');
    var x=226,y=265-1.65*t,curve='M226 298 L280 265 H351 L462 100 H534 L584 83.5';
    ['alt-dot','curve-alt'].forEach(function(n){el(n).style.display=heat?'inline':'none';});
    ['low','high'].forEach(function(n){el(n).style.display=read||heat?'none':'inline';});
    if(heat){
      var q=2*(t+20),b=-20+q/4;
      x=226+358*q/260;curve='M226 298 L584 83.5';
      point('alt-dot',x,265-1.65*b);
      txt('phase',labText('乙 · ', 'B · ')+b+labText(' ℃　各吸热 ', ' °C. Heat per sample ')+q+' kJ');txt('axis',labText('0 至 260 kJ', '0–260 kJ'));
      txt('gtitle',labText('同质量 · 同吸热量', 'Equal mass and heat input'));txt('rule',labText('甲为实线，乙为虚线', 'A solid · B dashed'));
      txt('caption',labText('甲和乙均从 −20 ℃ 开始加热。横轴表示各自吸收的热量。', 'A and B both start at −20°C. The horizontal axis shows the heat each sample absorbs.'));
    }else if(read){
      x=405;curve='M226 '+y+' H584';
      txt('phase',t<0?labText('零下', 'Below zero'):t===0?labText('零刻度', 'Zero'):labText('零上', 'Above zero'));txt('axis',labText('相同读数', 'Same reading'));
      txt('gtitle',labText('温度水平线', 'Temperature line'));txt('rule',t===0?labText('零线与液面齐平', 'Level at zero'):labText('离零线 ', 'From zero ')+Math.abs(t)+' ℃');
      txt('caption',labText('沿液柱顶端看刻度。右图用水平线标出相同温度。', 'Read across at the top of the liquid column. The horizontal line shows the same temperature.'));
    }else{
      x=t<0?226+2.7*(t+20):t===0?315.5:t<100?351+1.11*t:t===100?498:534+5*(t-100);
      txt('phase',t<0?labText('冰升温', 'Warming ice'):t===0?labText('熔化过程', 'Melting'):t<100?labText('水升温', 'Warming water'):t===100?labText('沸腾过程', 'Boiling'):labText('水蒸气升温', 'Warming steam'));
      txt('axis',labText('加热阶段', 'Heating stage'));txt('gtitle',labText('冰、水和水蒸气', 'Ice, water and steam'));
      txt('rule',t===0||t===100?labText('相变吸热，温度不变', 'Constant T · heat in'):labText('单一物态下吸热升温', 'One phase · T rises'));
      txt('caption',labText('一个标准大气压，横轴按过程分段，长度不表示实际时长。', 'One standard atmosphere. Segment lengths show stages without specifying durations.'));
    }
    el('curve').setAttribute('d',curve);point('dot',x,y);point('halo',x,y);
  }
  _bs('pm-mode',upd);var thermometer=document.getElementById('pm-temp');
  thermometer.addEventListener('input',upd);thermometer.addEventListener('change',upd);
  document.getElementById('pm-reset').addEventListener('click',function(){_ss('pm-mode','"""
        + mode
        + """');el('temp').value='"""
        + str(temp_c)
        + """';upd();});
  upd();
})();"""
    )
    return _lab_document(
        _doc,
        _LAB_TERMS,
        params,
        register="instrument",
        title="温度计与加热曲线",
        subtitle="观察液面，标记熔化和沸腾区间，比较两种材料的温升。",
        body_html=body,
        script_js=js,
    )


def _build_phys_optics_wave_bench(params: dict[str, Any]) -> str:
    u_cm = _safe_int(params.get("u", 25), 25, lo=5, hi=40)
    f_cm = _safe_int(params.get("f", 10), 10, lo=5, hi=15)
    half_cover = bool(params.get("cover_half", False))
    if u_cm == f_cm:
        distance, image = "平行光", "无有限像"
    else:
        distance = f"{f_cm * u_cm / (u_cm - f_cm):.1f} cm"
        image = (
            "正立放大虚像"
            if u_cm < f_cm
            else "倒立放大实像"
            if u_cm < 2 * f_cm
            else "倒立等大实像"
            if u_cm == 2 * f_cm
            else "倒立缩小实像"
        )
    bench_mode = _seg_group(
        "ow-mode",
        "选择光学实验",
        [("lens", "凸透镜"), ("interface", "反射与折射"), ("mirror", "平面镜")],
        "lens",
    )
    media = _seg_group(
        "ow-medium",
        "选择下方介质",
        [("water", "水"), ("glass", "玻璃"), ("air", "空气")],
        "water",
    )
    body = f"""<section class="ctrl-bar">
  {bench_mode}
  <button type="button" id="ow-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div id="ow-bench">
<section class="ctrl-bar">
  <label for="ow-u">物距 <i>u</i> (<i>f</i>={f_cm}cm): <strong id="ow-uv">{u_cm} cm</strong>
    <input class="lk-slider" id="ow-u" type="range" min="5" max="40" value="{u_cm}" aria-label="调整物距 u">
  </label>
  <label for="ow-cov"><input id="ow-cov" type="checkbox" aria-label="遮挡上半透镜"{" checked" if half_cover else ""}> 遮挡上半透镜</label>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>物距 u / 焦距 f</span><strong id="ow-k-u">{u_cm} / {f_cm} cm</strong></div>
  <div class="lk-kpi"><span>像距 v</span><strong id="ow-k-v">{distance}</strong></div>
  <div class="lk-kpi"><span>成像规律</span><strong id="ow-k-s">{image}</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="凸透镜动态光具座">
      <title>凸透镜成像光具座</title>
      <desc>横轴标出焦点和二倍焦距，实线表示光线，虚线表示反向延长线。遮住镜片上半部，观察下半部透射的光线。</desc>
      {_defs_4layer("ow")}
      <defs><clipPath id="ow-plot-clip"><rect x="36" y="30" width="568" height="308" rx="6"/></clipPath></defs>
      <rect x="0" y="0" width="640" height="400" fill="url(#ow-dots)"></rect>
      <line x1="42" y1="200" x2="598" y2="200" stroke="var(--border-bright)" stroke-dasharray="5 4" stroke-width="1.6"></line>
      <g data-s="1">
        <path id="ow-lens" d="M309 200 A11 108 0 0 0 331 200" fill="url(#ow-g-info)" stroke="var(--text)" stroke-width="2"/>
        <path id="ow-mask" d="M309 200 A11 108 0 0 1 331 200" fill="url(#ow-g-info)" stroke="var(--text)" stroke-width="2"/>
        <text class="th" x="100" y="31">物 · 橙色</text>
        <text class="th" x="540" y="31">像 · 绿色</text>
        {"".join(f'<circle id="ow-dot{i}" cx="{320 + 55 * m}" cy="200" r="3" fill="var(--text)"/><text class="t" id="ow-mark{i}" x="{320 + 55 * m}" y="343" text-anchor="middle">{label}</text>' for i, (m, label) in enumerate([(-2, "2F"), (-1, "F"), (1, "F′"), (2, "2F′")]))}
      </g>
      <g data-s="2" clip-path="url(#ow-plot-clip)">
        <polyline id="ow-ray1" points="182,150 320,150 412,233" fill="none" stroke="var(--accent)" stroke-width="2.2"></polyline>
        <polyline id="ow-ray2" points="182,150 320,200 412,233" fill="none" stroke="var(--info)" stroke-width="2.2"></polyline>
        <line id="ow-ray1-ext" stroke="var(--accent)" stroke-dasharray="5 4" stroke-width="1.8" style="display:none"></line>
        <line id="ow-ray2-ext" stroke="var(--info)" stroke-dasharray="5 4" stroke-width="1.8" style="display:none"></line>
        <line id="ow-obj" x1="182" y1="200" x2="182" y2="150" stroke="var(--accent)" stroke-width="3.5"></line>
        <polygon id="ow-obj-tip" points="182,150 177,161 187,161" fill="var(--accent)"></polygon>
        <line id="ow-img" x1="412" y1="200" x2="412" y2="233" stroke="var(--ok)" stroke-width="3.5"></line>
        <polygon id="ow-img-tip" points="412,233 407,222 417,222" fill="var(--ok)"></polygon>
      </g>
      <g data-s="3">
        <text class="th" id="ow-svg-lbl" x="320" y="379" text-anchor="middle">{image}</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>薄凸透镜的近轴模型。物在左侧，光向右传播。虚像的像距记负，虚线表示出射光的反向延长线。</figcaption>
  <ol class="ve-cap">
    <li>把物体从两倍焦距外移向焦点。留意像距、像高和倒正如何变化。横纵比例随画面调整，同一帧内分别比较两段距离和两支箭头的高度。</li>
    <li>物距等于焦距时，同一物点的出射光线互相平行，有限远的光屏接不到清晰像。</li>
    <li>假设每个物点都有光通过未遮挡部分。遮挡使通过的光减少，成像位置和大小不变。光线和透镜厚度均为示意。</li>
  </ol>
</figure>
<div class="readout"><span class="pill" id="ow-out">{image}</span></div>
</div>
<div id="ow-boundary" style="display:none">
  <section class="ctrl-bar">
    <span id="ow-set-angle">
      {_slider("ow-angle", "入射方向", "ow-angle-v", "40°", -75, 75, 40, "移动入射光，负数切换到法线右侧")}
    </span>
    <span id="ow-set-media">{media}</span>
    <span id="ow-set-depth">
      {_slider("ow-depth", "物距", "ow-depth-v", "12 cm", 4, 24, 12, "改变物体到平面镜的垂直距离")}
    </span>
  </section>
  <div class="lk-kpi-bar" aria-live="polite">
    <span id="ow-boundary-a" class="lk-kpi">入射角</span>
    <span id="ow-boundary-b" class="lk-kpi">反射角</span>
    <span id="ow-boundary-c" class="lk-kpi">折射角</span>
  </div>
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="光从空气射向透明介质或平面镜的光路">
      <title>界面处的光路和镜像</title>
      <desc>改变入射方向和下方介质，或改变物体到竖直镜面的距离。</desc>
      <defs>
        {"".join(f'<marker id="ow-arrow-{i}" markerWidth="5" markerHeight="5" refX="3" refY="2.5" orient="auto"><path d="M0 0 L5 2.5 L0 5Z" fill="var(--{tone})"/></marker>' for i, tone in enumerate(("accent", "ok", "info")))}
      </defs>
      <g id="ow-glass">
        <path id="ow-slab" d="M30 200H610V358H30Z" fill="var(--info)" opacity="0.09"/>
        <path id="ow-surface" d="M30 200H610" stroke="var(--text)" stroke-width="2"/>
        <path d="M320 41V358" stroke="var(--text-2)" stroke-dasharray="5 4" stroke-width="1.6"/>
        <path id="ow-inc" fill="none" stroke="var(--accent)" stroke-width="3" marker-mid="url(#ow-arrow-0)"/>
        <path id="ow-refl" fill="none" stroke="var(--ok)" stroke-width="3" marker-mid="url(#ow-arrow-1)"/>
        <path id="ow-trans" fill="none" stroke="var(--info)" stroke-width="3" marker-mid="url(#ow-arrow-2)"/>
        <path id="ow-arc-a" fill="none" stroke="var(--accent)" stroke-width="2"/>
        <path id="ow-arc-b" fill="none" stroke="var(--ok)" stroke-width="2"/>
        <path id="ow-arc-c" fill="none" stroke="var(--info)" stroke-width="2"/>
        <circle cx="320" cy="200" r="4" fill="var(--text)"/>
        <text x="320" y="30" class="ts" text-anchor="middle">法线</text>
        <text x="86" y="108" class="th" text-anchor="middle">空气</text>
        <text x="86" y="294" class="th" text-anchor="middle" id="ow-lower">水</text>
        <text x="320" y="380" class="ts" text-anchor="middle" id="ow-key">橙色入射 · 绿色反射 · 蓝色折射</text>
      </g>
      <g id="ow-plane" style="display:none">
        <path d="M320 52V346" stroke="var(--text)" stroke-width="4"/>
        {"".join(f'<path d="M320 {y}l10 -9" stroke="var(--text-2)" stroke-width="1.5"/>' for y in range(68, 347, 13))}
        <path id="ow-m-axis" stroke="var(--text-2)" fill="none" stroke-dasharray="3 6"/>
        <path id="ow-m-virtual" stroke="var(--ok)" stroke-width="2.4" fill="none" stroke-dasharray="6 5"/>
        <path id="ow-m-in" fill="none" stroke="var(--accent)" stroke-width="3" marker-mid="url(#ow-arrow-0)"/>
        <path id="ow-m-in2" fill="none" stroke="var(--accent)" stroke-width="3" marker-mid="url(#ow-arrow-0)"/>
        <path id="ow-m-out" fill="none" stroke="var(--ok)" stroke-width="3" marker-mid="url(#ow-arrow-1)"/>
        <path id="ow-m-out2" fill="none" stroke="var(--ok)" stroke-width="3" marker-mid="url(#ow-arrow-1)"/>
        <circle id="ow-m-src" r="7" cx="212" cy="185" fill="var(--accent)"/>
        <circle id="ow-m-img" r="7" cx="428" cy="185" fill="none" stroke="var(--ok)" stroke-dasharray="4 2" stroke-width="2.5"/>
        <text x="100" y="43" text-anchor="middle" class="th">物点</text>
        <text x="357" y="63" text-anchor="middle" class="th">镜面</text>
        <text x="540" y="43" text-anchor="middle" class="th">虚像点</text>
        <text x="472" y="346" text-anchor="middle" class="ts">虚线为反向延长线</text>
      </g>
    </svg>
  </div>
  <p class="kit-sub" id="ow-explain"></p>
</div>"""
    js = (
        _JS_SEG_HELPER
        + """
(function(){
  function el(k){return document.getElementById('ow-'+k);}
  function put(node,a){Object.keys(a).forEach(function(k){node.setAttribute(k,a[k]);});}
  function show(node,yes){node.style.display=yes?'inline':'none';}
  function bar(id,x,y,opacity){
    var arrow=el(id),tip=el(id+'-tip'),size=Math.min(10,Math.abs(y-200)*0.64);
    var tail=y+(y<200?size:-size),w=size*0.52;
    put(arrow,{x1:x,x2:x,y2:y,opacity:opacity});
    put(tip,{points:[x,y,x-w,tail,x+w,tail].join(' '),opacity:opacity});
  }
  var sl=document.getElementById('ow-u'),cb=document.getElementById('ow-cov'),f="""
        + str(f_cm)
        + """;
  function upd(){
    var u=+sl.value,cover=cb.checked,parallel=u===f;
    var v=parallel?0:f*u/(u-f),m=v/u;
    var scale=Math.min(8,264/Math.max(2*f,u,Math.abs(v))),h=Math.min(50,118/Math.max(1,Math.abs(m)));
    var ox=320-scale*u,oy=200-h,ix=320+scale*v,iy=200+h*m;
    var kind=parallel?labText('无有限像', 'No finite image'):u<f?labText('正立放大虚像', 'Virtual, upright, larger'):u<2*f?labText('倒立放大实像', 'Real, inverted, larger'):u===2*f?labText('倒立等大实像', 'Real, inverted, same size'):labText('倒立缩小实像', 'Real, inverted, smaller');
    el('uv').textContent=u+' cm';
    el('k-u').textContent=u+' / '+f+' cm';
    el('k-v').textContent=parallel?labText('出射光平行', 'Parallel rays'):v.toFixed(1)+' cm';
    el('k-s').textContent=kind;
    var lensWidth=Math.min(11,0.34*u*scale);
    var arc='M'+(320-lensWidth)+' 200 A'+lensWidth+' 108 0 0 ';
    put(el('lens'),{d:arc+'0 '+(320+lensWidth)+' 200'});
    put(el('mask'),{d:arc+'1 '+(320+lensWidth)+' 200',fill:cover?'var(--text-2)':'url(#ow-g-info)'});
    [-2,-1,1,2].forEach(function(a,i){
      var x=320+a*f*scale;
      put(el('dot'+i),{cx:x});
      put(el('mark'+i),{x:x,y:Math.abs(a)===2&&f*scale<32?310:344});
    });
    bar('obj',ox,oy,1);
    show(el('img'),!parallel);show(el('img-tip'),!parallel);
    if(!parallel){
      bar('img',ix,iy,cover?0.5:1);
      el('img').setAttribute('stroke-dasharray',v<0?'5 4':'none');
    }
    // Paraxial refraction, with positive screen y directed downwards.
    [cover?218:oy,cover?262:200].forEach(function(y,j){
      var slope=(y-oy)/(scale*u)-(y-200)/(scale*f);
      var dx=v>0?v*scale:Math.min(268,slope>0?(331-y)/slope:slope<0?(y-48)/(-slope):268);
      var ray=el('ray'+(j+1)),ext=el('ray'+(j+1)+'-ext');
      put(ray,{points:[ox,oy,320,y,320+dx,y+dx*slope].join(' ')});
      show(ext,v<0);put(ext,{x1:320,y1:y,x2:ix,y2:iy});
    });
    el('svg-lbl').textContent=kind+(parallel?'':labText(' · 像高为物高的 ', ' · Height ratio ')+Math.abs(m).toFixed(2)+labText(' 倍', ' ×'));
    el('out').textContent=cover?(parallel?labText('遮半镜后通过的光减少，出射光仍平行', 'Less light gets through. The rays remain parallel.'):labText('下半部仍可成完整像，亮度降低', 'The lower half still forms a complete but dimmer image.')):labText('比较经过透镜不同位置的两条光线', 'Compare two rays through different parts of the lens.');
  }
  [sl,cb].forEach(function(node){node.addEventListener('input',upd);node.addEventListener('change',upd);});
  document.getElementById('ow-reset').addEventListener('click',function(){sl.value='"""
        + str(u_cm)
        + """';cb.checked="""
        + ("true" if half_cover else "false")
        + """;upd();});
  function ray(x1,y1,x2,y2,m){
    var r=m||0.5;
    return 'M'+x1+' '+y1+' L'+(x1+(x2-x1)*r)+' '+(y1+(y2-y1)*r)+' L'+x2+' '+y2;
  }
  function arc(id,r,theta,up){
    var sy=up?-1:1,dx=r*Math.sin(theta),dy=sy*r*Math.cos(theta);
    var sweep=(theta>0)===up?1:0;
    put(el(id),{d:theta===0?'M320 200':'M320 '+(200+sy*r)+' A'+r+' '+r+' 0 0 '+sweep+' '+(320+dx)+' '+(200+dy)});
  }
  function boundary(){
    var md=_gs('ow-mode','lens'),lens=md==='lens',mir=md==='mirror';
    document.getElementById('ow-bench').style.display=lens?'block':'none';
    document.getElementById('ow-boundary').style.display=lens?'none':'block';
    show(el('glass'),!mir);show(el('plane'),mir);
    show(el('set-depth'),mir);show(el('set-angle'),!mir);show(el('set-media'),!mir);
    var a=el('boundary-a'),b=el('boundary-b'),c=el('boundary-c');
    if(lens){
      a.textContent=labText('入射角', 'Incidence');b.textContent=labText('反射角', 'Reflection');c.textContent=labText('折射角', 'Refraction');
      return;
    }
    if(mir){
      var d=+el('depth').value,x=320-9*d,X=320+9*d,ext='';
      el('depth-v').textContent=d+' cm';
      put(el('m-src'),{cx:x});put(el('m-img'),{cx:X});put(el('m-axis'),{d:'M'+x+' 185H'+X});
      [100,275].forEach(function(y,i){
        put(el(i?'m-in2':'m-in'),{d:ray(x,185,320,y)});
        put(el(i?'m-out2':'m-out'),{d:ray(320,y,320-0.65*9*d,y+0.65*(y-185))});
        ext+='M320 '+y+' L'+X+' 185';
      });
      put(el('m-virtual'),{d:ext});
      a.textContent=labText('物距 ', 'Object distance ')+d+' cm';b.textContent=labText('像距 ', 'Image distance ')+d+' cm';c.textContent=labText('物像间距 ', 'Separation ')+(2*d)+' cm';
      el('explain').textContent=labText('俯视平面镜。实线到镜面后折回。虚线在镜后的交点没有实际光线会聚，不能用光屏直接接收。', 'Top view. Solid rays reflect at the plane mirror. Only their extensions meet behind the mirror. No screen there can capture this image.');
      return;
    }
    var m=_gs('ow-medium','water'),deg=+el('angle').value;
    var n=m==='water'?4/3:m==='glass'?1.5:1,ang=deg*Math.PI/180;
    var out=Math.asin(Math.sin(ang)/n),dx=139*Math.sin(ang),dy=139*Math.cos(ang);
    put(el('inc'),{d:ray(320-dx,200-dy,320,200,0.32)});
    put(el('refl'),{d:ray(320,200,320+dx,200-dy,0.42)});
    put(el('trans'),{d:ray(320,200,320+139*Math.sin(out),200+139*Math.cos(out))});
    show(el('refl'),n>1);show(el('surface'),n>1);show(el('slab'),n>1);
    put(el('refl'),{'stroke-dasharray':deg===0?'7 5':'none'});
    arc('arc-a',42,-ang,true);arc('arc-b',51,ang,true);arc('arc-c',42,out,false);
    show(el('arc-b'),n>1);
    el('lower').textContent=m==='water'?labText('水', 'Water'):m==='glass'?labText('玻璃', 'Glass'):labText('空气', 'Air');
    el('angle-v').textContent=(deg<0?labText('右侧 ', 'Right '):deg>0?labText('左侧 ', 'Left '):'')+Math.abs(deg)+'°';
    a.textContent=labText('入射角 ', 'Incidence ')+Math.abs(deg)+'°';
    b.textContent=n>1?labText('反射角 ', 'Reflection ')+Math.abs(deg)+'°':labText('无介质分界', 'No interface');
    c.textContent=n>1?labText('折射角 ', 'Refraction ')+(Math.abs(out)*180/Math.PI).toFixed(1)+'°':labText('沿直线传播', 'Straight path');
    el('key').textContent=n>1?labText('橙色入射 · 绿色反射 · 蓝色折射', 'Orange in · Green reflected · Blue out'):labText('同种均匀透明介质', 'Same medium');
    el('explain').textContent=n===1?labText('上下都是空气。橙、蓝两段属于同一条直线。', 'Air on both sides. The orange and blue segments are collinear.'):
      (deg===0?labText('正入射，反射光沿原路返回。重合部分用绿色虚线标出。', 'At normal incidence the ray returns along its path. Dashed green marks the overlap.'):labText('各角从法线量起，箭头表示光的传播方向。', 'Measure from the normal. Arrows show the direction of light.'))+
      labText('用单色光和理想平面界面。空气、水和玻璃的折射率分别近似取 1、4/3 和 1.50，读数供比较。', ' Use monochromatic light and a flat interface. Approximate indices are 1 for air, 4/3 for water and 1.50 for glass.');
  }
  _bs('ow-mode',boundary);_bs('ow-medium',boundary);
  ['ow-angle','ow-depth'].forEach(function(id){
    var input=document.getElementById(id);input.addEventListener('input',boundary);input.addEventListener('change',boundary);
  });
  document.getElementById('ow-reset').addEventListener('click',function(){
    _ss('ow-mode','lens');_ss('ow-medium','water');el('angle').value=40;el('depth').value=12;boundary();
  });
  boundary();
  upd();
})();"""
    )
    return _lab_document(
        _doc,
        _LAB_TERMS,
        params,
        register="blueprint",
        title="光具座、反射与折射",
        subtitle="移动物体，观察两条光线相交的位置。尝试遮住半片透镜。",
        body_html=body,
        script_js=js,
    )


def _build_phys_j_vernier_density(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "density_cyl")
    if mode not in ("density_cyl", "balance_rider", "ruler_est"):
        mode = "density_cyl"
    mass_g = _safe_float(params.get("mass_g"), 54.0, 10.0, 120.0)
    v1_ml = _safe_int(params.get("v1_ml"), 30, lo=20, hi=50)
    v2_ml = _safe_int(params.get("v2_ml"), 50, lo=30, hi=95)

    seg_mode = _seg_group(
        "jvd-mode",
        "选择测量与密度实验模块",
        [
            ("density_cyl", "量筒测密度 ρ=m/V"),
            ("balance_rider", "天平游码读数"),
            ("ruler_est", "刻度尺估读"),
        ],
        mode,
    )
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  {_slider("jvd-m", "物体质量 m", "jvd-mv", f"{mass_g:.1f} g", 10.0, 120.0, mass_g, "调节物体质量 m", step=0.1)}
  {_slider("jvd-v1", "初液面 V₁", "jvd-v1v", f"{v1_ml} mL", 20, 50, v1_ml, "调节量筒初体积 V1")}
  {_slider("jvd-v2", "末液面 V₂", "jvd-v2v", f"{v2_ml} mL", 30, 95, v2_ml, "调节放入物体后体积 V2")}
  <span id="jvd-length-ctrl" style="display:none">
    {_slider("jvd-length", "移动木条右端", "jvd-lv", "估读", 50, 400, 175, "移动木条右端，估读到 0.01 cm")}
  </span>
  <button type="button" id="jvd-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <span class="lk-kpi" id="jvd-k1">排开体积 ΔV = 20 cm³</span>
  <span class="lk-kpi" id="jvd-k2">密度 ρ = 2.70 g/cm³</span>
  <span class="lk-kpi" id="jvd-k3">沉浮判据: 下沉 (ρ &gt; 1.0)</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="量筒排水测密度、托盘天平游码读数与刻度尺估读台">
      <title>质量密度测量与刻度尺估读仪</title>
      <desc>同步展示量筒凹液面平视与沉浮判据、天平左物右码及游码左侧读数、刻度尺估读到分度值下一位</desc>
      {_defs_4layer_extra("jvd", 640, 400, '<clipPath id="jvd-clip"><rect x="28" y="34" width="584" height="328" rx="6"/></clipPath>')}
      <g clip-path="url(#jvd-clip)">
        <g id="jvd-g-den" data-s="1">
          <path d="M86 92V288H140V92 M221 92V288H275V92" fill="none" stroke="var(--text)" stroke-width="2.2"/>
          <rect id="jvd-liq1" x="88" y="232.5" width="50" height="55.5" fill="url(#jvd-wash-i)"/>
          <rect id="jvd-liq2" x="223" y="195.5" width="50" height="92.5" fill="url(#jvd-wash-i)"/>
          <path id="jvd-men1" d="M88 228.5Q113 236.5 138 228.5" fill="none" stroke="var(--info)" stroke-width="2"/>
          <path id="jvd-men2" d="M223 191.5Q248 199.5 273 191.5" fill="none" stroke="var(--info)" stroke-width="2"/>
          {"".join(f'<line x1="{x}" y1="{288 - i * 1.85}" x2="{x + (11 if i % 10 == 0 else 5)}" y2="{288 - i * 1.85}" stroke="var(--text-2)" stroke-width="1"/>' for x in (140, 275) for i in range(0, 101, 2))}
          {"".join(f'<text class="ts" x="{x + 14}" y="{293 - i * 1.85}">{i}</text>' for x in (140, 275) for i in [0, 20, 40, 60, 80, 100])}
          <path id="jvd-obj" d="M225 241 Q248 238 271 241V283Q248 286 225 283Z" fill="url(#jvd-wash-a)" stroke="var(--accent)" stroke-width="1.8"/>
          <path id="jvd-hold" d="M248 85V234" stroke="var(--text-2)" stroke-width="1.6"/>
          <line id="jvd-eye1" x1="58" y1="232.5" x2="140" y2="232.5" stroke="var(--info)" stroke-dasharray="4 3" stroke-width="1.5"/>
          <line id="jvd-eye2" x1="193" y1="195.5" x2="275" y2="195.5" stroke="var(--accent)" stroke-dasharray="4 3" stroke-width="1.5"/>
          <text class="ts" id="jvd-d-l1" x="113" y="316" text-anchor="middle">30 mL</text>
          <text class="ts" id="jvd-d-l2" x="248" y="316" text-anchor="middle">50 mL</text>
          <text class="ts" x="460" y="111" text-anchor="middle">与水的密度比较</text>
          <rect id="jvd-rho-bar" x="352" y="151" width="175" height="24" rx="2" fill="url(#jvd-wash-a)" stroke="var(--accent)" stroke-width="1.6"/>
          <line id="jvd-water" x1="417" y1="132" x2="417" y2="183" stroke="var(--info)" stroke-dasharray="4 3" stroke-width="2.2"/>
          <text class="ts" id="jvd-d-r1" x="460" y="198" text-anchor="middle">虚线为水 · 1.00 g/cm³</text>
          <text class="th" id="jvd-d-r2" x="460" y="256" text-anchor="middle">2.70 g/cm³</text>
          <text class="ts" id="jvd-d-r3" x="466" y="314" text-anchor="middle">保持全部浸没</text>
        </g>
        <g id="jvd-g-bal" style="display:none" data-s="2">
          <polygon points="302,220 338,220 320,180" fill="var(--text)"/>
          <path d="M120 180H520 M163 180V146 M477 180V146" fill="none" stroke="var(--text)" stroke-width="3.2"/>
          <rect x="118" y="136" width="90" height="10" rx="3" fill="var(--surface)" stroke="var(--text)" stroke-width="1.8"/>
          <rect x="432" y="136" width="90" height="10" rx="3" fill="url(#jvd-wash-i)" stroke="var(--info)" stroke-width="1.8"/>
          <rect x="144" y="104" width="38" height="32" rx="3" fill="url(#jvd-wash-a)" stroke="var(--accent)" stroke-width="1.8"/>
          <path d="M456 136V109 H469V100H485V109H498V136 Z" fill="url(#jvd-wash-i)" stroke="var(--info)" stroke-width="2"/>
          <text class="ts" x="163" y="87" text-anchor="middle">左盘 · 物体</text>
          <text class="ts" id="jvd-b-r" x="477" y="87" text-anchor="middle">右盘 · 砝码 50 g</text>
          <path d="M120 250H520" stroke="var(--text)" stroke-width="2"/>
          {"".join(f'<path d="M{120 + 8 * i} 250v{18 if i % 10 == 0 else 13 if i % 5 == 0 else 8}" stroke="var(--text-2)" stroke-width="1.3"/>' for i in range(51))}
          {"".join(f'<text x="{120 + 80 * i}" y="301" class="ts" text-anchor="middle">{i}</text>' for i in range(6))}
          <rect id="jvd-rider" x="440" y="227" width="17" height="23" rx="2" fill="url(#jvd-wash-a)" stroke="var(--accent)" stroke-width="2"/>
          <text class="t" id="jvd-b-rd" x="320" y="339" text-anchor="middle">游码左边缘 · 4.0 g</text>
        </g>
        <g id="jvd-g-rul" style="display:none" data-s="3">
          <rect x="92" y="176" width="456" height="58" rx="3" fill="var(--surface)" stroke="var(--text)" stroke-width="2"/>
          {"".join(f'<path d="M{120 + i * 10} 176v{24 if i % 10 == 0 else 17 if i % 5 == 0 else 11}" stroke="var(--text)" stroke-width="1.4"/>' for i in range(41))}
          {"".join(f'<text class="ts" x="{120 + i * 100}" y="220" text-anchor="middle">{i} cm</text>' for i in range(5))}
          <rect id="jvd-block" x="120" y="132" width="175" height="44" rx="0" fill="url(#jvd-wash-i)" stroke="var(--info)" stroke-width="2"/>
          <path id="jvd-rline" d="M295 191v-72m-6 47 6 10 6-10" fill="none" stroke="var(--accent)" stroke-width="1.8"/>
          <text class="th" id="jvd-r-lbl" x="412" y="273" text-anchor="middle">分度值 1 mm</text>
        </g>
      </g>
      <text class="th" id="jvd-tit" x="320" y="46" text-anchor="middle">量筒排水法</text>
      <text class="ts" id="jvd-foot" x="320" y="371" text-anchor="middle">平视凹液面最低处</text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>物体不吸水、不溶解。用细杆帮助圆柱形物体全部浸没，不带气泡，不溢水，忽略细杆排水。圆柱端面用弧线示意。密度按设定值计算，显示位数不代表仪器精度。</figcaption>
  <ol class="ve-cap">
    <li>先测干燥物体质量。用两次量筒示数之差求体积。若只让物体漂浮，差值仅表示浸入部分的体积。</li>
    <li>本天平左盘放物体，右盘放砝码。标尺局部放大，按游码左边缘读数。平衡时物体质量等于砝码总质量加游码示数。</li>
    <li>本刻度尺最小分度为 1 mm，左端对准零线。按题设估读到 0.1 mm，并以厘米记录到小数点后两位。</li>
  </ol>
</figure>"""
    js = (
        _JS_SEG_HELPER
        + """
(function(){
  function el(k){return document.getElementById('jvd-'+k);}
  function txt(k,v){el(k).textContent=v;}
  function set(k,a,v){el(k).setAttribute(a,v);}
  function show(k,b){el(k).style.display=b?'inline':'none';}
  function upd(){
    var mode=_gs('jvd-mode','density_cyl'),den=mode==='density_cyl',bal=mode==='balance_rider',rul=mode==='ruler_est';
    var m=+el('m').value,v1=+el('v1').value,v2=+el('v2').value,dv=v2-v1;
    show('g-den',den);show('g-bal',bal);show('g-rul',rul);show('length-ctrl',rul);
    el('m').disabled=rul;el('v1').disabled=el('v2').disabled=!den;el('length').disabled=!rul;
    txt('mv',m.toFixed(1)+' g');txt('v1v',v1+' mL');txt('v2v',v2+' mL');
    if(bal){
      var weights=5*Math.floor(m/5),rem=m-weights;
      set('rider','x',120+80*rem);txt('tit',labText('天平与标尺放大图', 'Balance · enlarged scale'));
      txt('b-r',labText('右盘 · 砝码 ', 'Right · weights ')+weights+' g');txt('b-rd',labText('游码左边缘 ', 'Rider edge ')+rem.toFixed(1)+' g');
      txt('foot',labText('标尺每小格 0.1 g', 'Division 0.1 g'));
      txt('k1',labText('砝码 ', 'Weights ')+weights+' g');txt('k2',labText('游码 ', 'Rider ')+rem.toFixed(1)+' g');txt('k3',labText('总质量 ', 'Total mass ')+m.toFixed(1)+' g');return;
    }
    if(rul){
      var width=+el('length').value,len=(width/100).toFixed(2)+' cm';
      set('block','width',width);set('rline','d','M'+(120+width)+' 191v-72m-6 47 6 10 6-10');
      txt('tit',labText('刻度尺 · 读到毫米下一位', 'Ruler · estimate to 0.1 mm'));txt('r-lbl',labText('长度 ', 'Length ')+len);txt('foot',labText('这里从零刻度量起', 'Measure from zero'));
      txt('k1',labText('分度值 1 mm', 'Division 1 mm'));txt('k2',labText('估读到 0.1 mm', 'Estimate to 0.1 mm'));txt('k3',len);return;
    }
    [v1,v2].forEach(function(v,i){
      var j=i+1,h=v*1.85,y=288-h,x=i===0?88:223;
      set('liq'+j,'y',y);set('liq'+j,'height',h);set('eye'+j,'y1',y);set('eye'+j,'y2',y);
      set('men'+j,'d','M'+x+' '+(y-4)+' q25 8 50 0');txt('d-l'+j,v+' mL');
    });
    txt('tit',labText('两次量筒读数 · 每小格 2 mL', 'Two readings · 2 mL per step'));txt('foot',labText('视线与凹液面的最低处相平', 'Read the bottom at eye level'));
    var ok=dv>0;['obj','hold','water','rho-bar','d-r1'].forEach(function(k){show(k,ok);});
    if(!ok){
      txt('k1',labText('体积差 ', 'Change in volume ')+dv+' mL');txt('k2',labText('不能求密度', 'No valid density'));txt('k3',labText('请检查两次读数', 'Check both readings'));
      txt('d-r2',labText('末读数应大于初读数', 'Final must exceed initial'));txt('d-r3',labText('核对是否漏水或抄反', 'Check for leaks or swapped values'));return;
    }
    var height=1.85*dv*(50/46)*(50/46),top=284-height;
    var bend=Math.min(3,height/3);
    set('obj','d','M225 '+top+' q23 '+(-bend)+' 46 0V284q-23 '+bend+' -46 0Z');
    set('hold','d','M248 85V'+(top-bend/2));
    var rho=m/dv,scale=210/Math.max(rho,1);
    var num=(Math.abs(rho-1)>0&&Math.abs(rho-1)<0.005)?rho.toFixed(4):rho.toFixed(2);
    set('rho-bar','width',scale*rho);set('water','x1',352+scale);set('water','x2',352+scale);
    txt('d-r2',num+' g/cm³');txt('d-r3',rho>23?labText('数值异常大，请复核', 'High value · check inputs'):labText('保持全部浸没', 'Fully immersed'));
    txt('k1',labText('体积差 ', 'Change in volume ')+dv+' cm³');txt('k2',labText('密度 ', 'Density ')+num+' g/cm³');
    txt('k3',labText('水中松手后', 'In water · ')+(rho>1?labText('下沉', 'Sinks'):rho<1?labText('上浮后漂浮', 'Rises and floats'):labText('悬浮', 'Neutral buoyancy')));
  }
  _bs('jvd-mode',upd);
  ['jvd-m','jvd-v1','jvd-v2','jvd-length'].forEach(function(id){
    var input=document.getElementById(id);input.addEventListener('input',upd);input.addEventListener('change',upd);
  });
  document.getElementById('jvd-reset').addEventListener('click',function(){_ss('jvd-mode','"""
        + mode
        + """');el('m').value='"""
        + str(mass_g)
        + """';el('v1').value='"""
        + str(v1_ml)
        + """';el('v2').value='"""
        + str(v2_ml)
        + """';el('length').value='175';upd();});upd();
})();"""
    )
    return _lab_document(
        _doc,
        _LAB_TERMS,
        params,
        register="instrument",
        title="量筒、天平与刻度尺",
        subtitle="先称质量，再比较两次体积读数。换到刻度尺试一试估读。",
        body_html=body,
        script_js=js,
    )


def _build_phys_j_sound_oscilloscope(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "wave_3factors")
    if mode not in ("wave_3factors", "timbre_harmonic", "echo_sonar"):
        mode = "wave_3factors"
    amp = _safe_float(params.get("amp"), 1.5, 0.5, 3.0)
    freq = _safe_int(params.get("freq"), 400, lo=100, hi=1000)
    timbre = _safe_str(params.get("timbre"), "tuning_fork")
    if timbre not in ("tuning_fork", "flute", "violin"):
        timbre = "tuning_fork"
    dist_m = _safe_int(params.get("dist_m"), 340, lo=17, hi=680)

    seg_mode = _seg_group(
        "jso-mode",
        "选择声学示波或回声测距模式",
        [
            ("wave_3factors", "振幅与频率"),
            ("timbre_harmonic", "音色与谐波"),
            ("echo_sonar", "回声测距 340m/s"),
        ],
        mode,
    )
    seg_tim = _seg_group(
        "jso-tim",
        "选择发声乐器音色",
        [("tuning_fork", "音叉模型"), ("flute", "长笛模型"), ("violin", "提琴模型")],
        timbre,
    )
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  {seg_tim}
  {_slider("jso-amp", "相对振幅 A", "jso-av", f"{amp:.1f}", 0.5, 3.0, amp, "调节振幅大小", step=0.1)}
  {_slider("jso-freq", "基频 f", "jso-fv", f"{freq} Hz", 100, 1000, freq, "调节振动频率")}
  {_slider("jso-dist", "障碍距离 d", "jso-dv", f"{dist_m} m", 17, 680, dist_m, "调节回声测距距离")}
  <button type="button" id="jso-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <span class="lk-kpi" id="jso-k1">相对振幅 1.5</span>
  <span class="lk-kpi" id="jso-k2">基频 400 Hz</span>
  <span class="lk-kpi" id="jso-k3">回声往返: t = 2.00 s</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="声波示波器三要素波形图与空气中回声测距">
      <title>声波示波器三要素与回声测距实验室</title>
      <desc>横轴表示时间，纵轴表示相对声压。可切换到空气中回声测距。</desc>
      {_defs_4layer_extra("jso", 640, 400, '<clipPath id="jso-clip"><rect x="44" y="54" width="552" height="248" rx="6"/></clipPath>')}
      <g clip-path="url(#jso-clip)">
        <rect x="48" y="58" width="544" height="240" rx="8" fill="var(--bg)" fill-opacity="0.78" stroke="var(--border-bright)" stroke-width="1.4"/>
        <g id="jso-g-wave" data-s="1">
          <path d="M78 178H574 M78 80V277 M324 80V277 M570 80V277" stroke="var(--border-bright)" stroke-width="1.4" stroke-dasharray="4 4" fill="none"/>
          <text class="ts" x="78" y="290" text-anchor="middle">0</text>
          <text class="ts" x="324" y="290" text-anchor="middle">5 ms</text>
          <text class="ts" x="570" y="290" text-anchor="end">10 ms</text>
          <path id="jso-ref" d="" fill="none" stroke="var(--info)" stroke-width="1.8" stroke-dasharray="5 4"/>
          <path id="jso-path" d="" fill="none" stroke="var(--accent)" stroke-width="2.4" stroke-linecap="round"/>
          <line id="jso-amp-line" x1="66" y1="178" x2="66" y2="132" stroke="var(--info)" stroke-width="2" marker-end="url(#jso-ah-i)"/>
        </g>
        <g id="jso-g-echo" style="display:none" data-s="2">
          <circle cx="110" cy="186" r="18" fill="url(#jso-wash-i)" stroke="var(--info)" stroke-width="2"/>
          <rect id="jso-wall" x="515" y="120" width="24" height="140" rx="3" fill="url(#jso-wash-a)" stroke="var(--accent)" stroke-width="2"/>
          <line id="jso-go" x1="130" y1="173" x2="515" y2="173" stroke="var(--info)" stroke-width="2.4" marker-end="url(#jso-ah-i)"/>
          <line id="jso-bk" x1="515" y1="199" x2="130" y2="199" stroke="var(--accent)" stroke-width="2.4" stroke-dasharray="6 4" marker-end="url(#jso-ah-a)"/>
          <text class="ts" x="108" y="235" text-anchor="middle">收发器</text>
          <text class="ts" id="jso-echo-range" x="320" y="94" text-anchor="middle">单程 340 m</text>
        </g>
      </g>
      <text class="th" id="jso-tit" x="320" y="38" text-anchor="middle">相对声压随时间变化</text>
      <text class="ts" id="jso-w-lbl" x="320" y="330" text-anchor="middle">横轴时间 · 纵轴相对声压</text>
      <text class="ts" id="jso-foot" x="320" y="368" text-anchor="middle">比较同样长的时间内的周期数</text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>波形取自简化的谐波模型，纵轴按峰值标定。保持接收位置、波形和频率相同，振幅越大，听起来通常越响。</figcaption>
  <ol class="ve-cap">
    <li>横轴是同一测点的时间，完整窗口为 10 ms。比较频率时数完整周期，不能在这里量波长。</li>
    <li>音色还受起音和衰减等因素影响。比较模型时，蓝虚线为相同基频、相同峰值的正弦参考波，橙线为所选模型。</li>
    <li>收发器和反射面均静止，空气中声速取 340 m/s。经过时间是往返用时。0.1 s 是本例采用的分辨时间估计，实际还与声音的强度和时长等有关。</li>
  </ol>
</figure>"""
    js = (
        _JS_SEG_HELPER
        + """
(function(){
  function el(k){return document.getElementById('jso-'+k);}
  function txt(k,v){el(k).textContent=v;}
  function set(k,a,v){el(k).setAttribute(a,v);}
  function show(k,b){el(k).style.display=b?'inline':'none';}
  function upd(){
    var mode=_gs('jso-mode','wave_3factors'),tb=_gs('jso-tim','tuning_fork'),echo=mode==='echo_sonar';
    var a=+el('amp').value,f=+el('freq').value,d=+el('dist').value,time=2*d/340;
    var instrument=tb==='tuning_fork'?labText('音叉', 'Fork'):tb==='flute'?labText('长笛', 'Flute'):labText('提琴', 'Violin');
    el('dist').disabled=!echo;el('amp').disabled=el('freq').disabled=echo;
    show('g-wave',!echo);show('g-echo',echo);el('tim').style.display=echo?'none':'inline-flex';
    txt('av',a.toFixed(1));txt('fv',f+' Hz');txt('dv',d+' m');
    txt('k1',echo?labText('单程 ', 'One way ')+d+' m':labText('相对振幅 ', 'Relative amplitude ')+a.toFixed(1));
    txt('k2',echo?labText('往返 ', 'Round trip ')+(2*d)+' m':labText('基频 ', 'Fundamental ')+f+' Hz');
    txt('k3',echo?labText('往返 ', 'Round trip ')+time.toFixed(2)+' s':labText('周期 ', 'Period ')+(1000/f).toFixed(3)+' ms');
    if(echo){
      var scale=d<=85?85:d<=170?170:d<=340?340:680,wx=130+420*d/scale;
      set('wall','x',wx);set('go','x2',wx);set('bk','x1',wx);
      txt('tit',labText('空气中的回声 · 声速 340 m/s', 'Echo in air · 340 m/s'));
      txt('echo-range',labText('单程 ', 'One way ')+d+labText(' m · 本档满幅 ', ' m · full scale ')+scale+' m');
      txt('w-lbl',labText('往返时间 = ', 'Round trip = ')+(2*d)+' m ÷ 340 m/s');
      txt('foot',d===17?labText('往返时间恰为 0.10 s', 'Round trip = 0.10 s'):labText('往返时间超过 0.10 s', 'Round trip over 0.10 s'));return;
    }
    function wave(x){
      if(tb==='tuning_fork')return Math.sin(x);
      if(tb==='flute')return 0.82*Math.sin(x)+0.32*Math.sin(2*x);
      return 0.72*Math.sin(x)+0.38*Math.sin(2*x)+0.22*Math.sin(3*x);
    }
    var peak=0,pts=[],ref=[];
    for(var i=0;i<2048;i++)peak=Math.max(peak,Math.abs(wave(2*Math.PI*i/2048)));
    for(var j=0;j<=720;j++){
      var u=j/720,x=78+u*492,ph=2*Math.PI*f*0.010*u,prefix=(j?'L':'M')+x.toFixed(2)+' ';
      pts.push(prefix+(178-30*a*wave(ph)/peak).toFixed(2));ref.push(prefix+(178-30*a*Math.sin(ph)).toFixed(2));
    }
    document.getElementById('jso-path').setAttribute('d',pts.join(' '));document.getElementById('jso-ref').setAttribute('d',ref.join(' '));set('amp-line','y2',178-30*a);
    show('ref',mode==='timbre_harmonic');
    txt('tit',instrument+labText('模型 · 相对声压随时间变化', ' · relative pressure'));
    txt('w-lbl',labText('横轴时间 · 纵轴相对声压', 'Time vs relative pressure'));
    txt('foot',mode==='timbre_harmonic'?labText('与同基频正弦参考波比较', 'Compare with a sine at the same frequency'):labText('10 ms 内经过 ', 'In 10 ms ')+(f/100).toFixed(2)+labText(' 个周期', ' cycles'));
  }
  _bs('jso-mode',upd);_bs('jso-tim',upd);
  ['jso-freq','jso-amp','jso-dist'].forEach(function(id){
    var input=document.getElementById(id);input.addEventListener('input',upd);input.addEventListener('change',upd);
  });
  document.getElementById('jso-reset').addEventListener('click',function(){
    _ss('jso-mode','"""
        + mode
        + """');_ss('jso-tim','"""
        + timbre
        + """');el('amp').value='"""
        + str(amp)
        + """';
    el('freq').value='"""
        + str(freq)
        + """';el('dist').value='"""
        + str(dist_m)
        + """';upd();
  });upd();
})();"""
    )
    return _lab_document(
        _doc,
        _LAB_TERMS,
        params,
        register="instrument",
        title="声波示波器与回声测距",
        subtitle="固定时间窗口，比一比波形。切换到回声实验观察声音的往返路程。",
        body_html=body,
        script_js=js,
    )


def build_j_phys_g6_builders() -> dict[str, Callable[[dict[str, Any]], str]]:
    return {
        "phys_j_vernier_density_v1": _build_phys_j_vernier_density,
        "phys_j_sound_oscilloscope_v1": _build_phys_j_sound_oscilloscope,
    }


__all__ = ["J_PHYS_G6_TEMPLATE_IDS", "build_j_phys_g6_builders"]
