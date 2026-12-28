"""DC measurement experiments for meter conversion, voltammetry and source fitting."""

from __future__ import annotations

from typing import Any

from ..shell import _defs_4layer_extra, _safe_float, _seg_group
from .h_phys_b import _experiment
from .h_phys_labels import _MECHANICS_CIRCUITS

# The generator and the English caption lookup share the same authored cases.
# Each entry fixes the connection, variable resistance, device resistance and EMF.
_LESSONS = {
    "t03.s1": (
        "range_v",
        100,
        100,
        1.5,
        "先用表头的满偏电流和内阻算出满偏电压。接入附加电阻后，哪一个量仍由表头本身决定？",
        "Find the voltage at full deflection. What stays fixed when a resistor is added?",
    ),
    "t03.s2": (
        "range_a",
        50,
        100,
        3.0,
        "先估计有多少电流绕过表头。调小分流电阻，量程和表针读数分别怎样变？",
        "Predict the bypass current. Reduce the shunt and compare the range with the pointer reading.",
    ),
    "t03.s3": (
        "range_v",
        150,
        50,
        1.5,
        "保持表头内阻不变，把电压量程从 2 V 改到 2.5 V。需要再串联多大的电阻？",
        "Keep the coil resistance fixed. How much series resistance raises the range from 2 V to 2.5 V?",
    ),
    "t04.s1": (
        "va_outer",
        60,
        100,
        3.0,
        "保持待测电阻不变，切换内接和外接。哪次电流表多测了一条支路的电流？",
        "Keep the resistor fixed. In which connection does the ammeter also count a second branch?",
    ),
    "t04.s2": (
        "va_inner",
        90,
        45,
        4.5,
        "从 45 Ω 附近开始，比较两种接法的相对误差。待测电阻变大，哪一种误差会减小？",
        "Start near 45 Ω and compare relative errors. Which one falls as the test resistance rises?",
    ),
    "t04.s3": (
        "va_divider",
        120,
        80,
        3.0,
        "改变滑片上方的电阻。负载接入后，实际分压与空载估计相比有什么变化？",
        "Move the tap. How does the loaded output compare with the open-circuit estimate?",
    ),
    "t04.s4": (
        "va_outer",
        100,
        150,
        4.5,
        "已知电压表内阻，怎样从总电流里扣除流过电压表的部分？再用读数还原待测阻值。",
        "Subtract the voltmeter current from the total and recover the resistance from the readings.",
    ),
    "t10.s1": (
        "emf_ideal",
        120,
        20,
        3.0,
        "先记下两组读数，用电压差和电流差求斜率。向左延长直线，纵轴截距表示什么？",
        "Take two readings. Find the slope from the changes in voltage and current. What is the intercept?",
    ),
    "t10.s2": (
        "emf_source",
        80,
        50,
        4.5,
        "电压表跨接电源时，电流表少测了哪一路电流？比较图线截距和电源电动势。",
        "With the voltmeter across the source, which current is missed? Compare the intercept with the EMF.",
    ),
    "t10.s3": (
        "emf_load",
        50,
        10,
        3.0,
        "电压表只跨负载时，电流表内阻上的压降去了哪里？用图线斜率检查测得的内阻。",
        "With the voltmeter across the load, locate the ammeter drop. Check the slope against the source resistance.",
    ),
    "t10.s4": (
        "emf_ideal",
        160,
        40,
        6.0,
        "在理想表模式下改变负载，记录 R 和 1/I。用这条直线的斜率能求出电动势吗？",
        "Use ideal meters. Record R and 1/I for several loads. Can the slope give you the EMF?",
    ),
}


def meter_lesson(kid: str) -> dict[str, Any] | None:
    if not kid.startswith("h_phys.u07."):
        return None
    entry = _LESSONS.get(kid.removeprefix("h_phys.u07."))
    if entry is None:
        return None
    mode, rv, rx, emf, prompt, _ = entry
    return {"mode": mode, "r_var": rv, "r_x": rx, "e_volt": emf, "subtitle_zh": prompt}


# These 1.2.9 lessons were authored against the combined DC, AC and gauge
# panel. Match only their original settings. New presets and teacher overrides
# keep the exact wiring requested by the lesson.
_OLD_METER_DEFAULTS = {
    "t03": (("ideal", 3, 1, 4, 2), ("ideal", 3, 1, 4, 6), ("ideal", 3, 1, 4, 12)),
    "t04": (
        ("outer", 3, 1, 4, 3),
        ("inner", 3, 1, 4, 3),
        ("ideal", 3, 1, 6, 6),
        ("outer", 3, 1, 12, 12),
    ),
    "t10": (
        ("ideal", 3, 2, 6, 6),
        ("er_out", 3, 2, 6, 6),
        ("er_in", 3, 2, 6, 6),
        ("er_out", 3, 2, 12, 6),
    ),
}


def legacy_circuit_lesson(kid: str, defaults: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """Select the instrument named by a legacy caption without modifying the installed pack."""
    original = ("phys_circuit_ohm_v1", defaults)
    fields = ("meter_mode", "emf", "r_int", "r1", "r2")
    if set(defaults) != {*fields, "subtitle_zh"}:
        return original
    text = defaults["subtitle_zh"]
    if not isinstance(text, str) or text not in _MECHANICS_CIRCUITS:
        return original
    branch, _, step = kid.rpartition(".")
    if branch == "h_phys.u07.t02" and text.startswith("选择量具"):
        kind = {"s1": "10", "s2": "20", "s3": "screw", "s4": "50"}.get(step)
        if kind:
            return original[0], {**defaults, "study": "gauge", "gauge_kind": kind}
    if branch in {f"h_phys.u11.t{i:02}" for i in range(1, 7)} and text.startswith(
        ("选交流实验", "在交流实验")
    ):
        ac = {**defaults, "study": "ac"}
        if branch == "h_phys.u11.t04":
            ac["ac_load"] = "open"
        elif kid == "h_phys.u11.t03.s2":
            ac["ac_load"] = "half"
        return original[0], ac
    lesson = meter_lesson(kid)
    if lesson is not None:
        topic = branch.rsplit(".", 1)[-1]
        expected = _OLD_METER_DEFAULTS[topic][int(step[1:]) - 1]
        if tuple(defaults[key] for key in fields) == expected:
            return "phys_wheatstone_halfdeflect_v1", lesson
    return original


_MODES = {
    "range": [("range_v", "电压量程"), ("range_a", "电流量程")],
    "va": [("va_outer", "电流表外接"), ("va_inner", "电流表内接"), ("va_divider", "分压接法")],
    "emf": [("emf_ideal", "理想表"), ("emf_source", "测路端电压"), ("emf_load", "测负载电压")],
}
METER_MODES = frozenset(key for choices in _MODES.values() for key, _ in choices)
_TITLES = {
    "range": (
        "表头与量程",
        "表头满偏电流为 10 mA。测电压时直接接理想电源，测电流时串联 200 Ω 保护电阻。",
    ),
    "va": (
        "伏安法测电阻",
        "电流表内阻 2 Ω，电压表内阻 1 kΩ。分压实验改用理想电表，变阻器总阻值 210 Ω。",
    ),
    "emf": (
        "用电压和电流反推电源参数",
        "实际电表内阻分别为 2 Ω 和 1 kΩ。虚线为理想关系，实线由电表读数拟合。",
    ),
}
_INTRO_CONDITIONS = "表头满偏电流为 1 mA。测电压时直接接理想电源，测电流时串联 200 Ω 保护电阻。"
_LABELS = {
    _INTRO_CONDITIONS: "Full scale is 1 mA. An ideal supply drives the voltmeter directly and the ammeter through 200 Ω.",
    **{entry[4]: entry[5] for entry in _LESSONS.values()},
    _TITLES["range"][0]: "Meter conversion",
    _TITLES["range"][
        1
    ]: "Full scale is 10 mA. An ideal supply drives the voltmeter directly and the ammeter through 200 Ω.",
    _TITLES["va"][0]: "Measuring resistance",
    _TITLES["va"][
        1
    ]: "Ammeter 2 Ω and voltmeter 1 kΩ. The divider uses ideal meters and a 210 Ω track.",
    _TITLES["emf"][0]: "Measuring EMF and internal resistance",
    _TITLES["emf"][
        1
    ]: "Meter resistances are 2 Ω and 1 kΩ. The dashed line is ideal. The solid line shows the readings.",
    "电压量程": "Voltmeter",
    "电流量程": "Ammeter",
    "电流表外接": "A outside",
    "电流表内接": "A inside",
    "分压接法": "Divider",
    "理想表": "Ideal meters",
    "测路端电压": "Terminal voltage",
    "测负载电压": "Load voltage",
    "切换接法": "Change wiring",
    "重置": "Reset",
    "电源电动势": "Source EMF",
    "实验接线和测量结果": "Circuit and measurements",
    "表头内阻": "Coil resistance",
    "待测电阻": "Test resistance",
    "电源内阻": "Internal resistance",
    "附加电阻": "Added resistance",
    "变阻器": "Rheostat",
    "负载电阻": "Load resistance",
}


# Shared two-terminal circuit. The positive contact is at the top of the source.
_WIRING = """
<g stroke="var(--text)" stroke-width="2.3" fill="none" stroke-linejoin="round">
  <path d="M40 136 V66 H72 M146 66 H167 M40 158 V248 H285 M23 136 H57 M30 158 H50"/>
  <rect x="72" y="54" width="74" height="24" rx="2"/>
</g>
<g class="th" text-anchor="middle">
  <text x="23" y="184">E</text>
  <text x="26" y="126">+</text>
  <text id="met-top" x="109" y="39">R</text>
  <text id="met-bottom" x="165" y="284">U</text>
</g>
"""

_RANGE_FIGURE = """
<g stroke="var(--text)" stroke-width="2.3" fill="none">
  <path d="M167 66 H285 V135 M285 177 V248"/>
  <circle cx="285" cy="156" r="21" stroke="var(--info)"/>
  <g id="met-shunt">
    <path d="M170 66 V120 M170 192 V248"/>
    <rect x="158" y="120" width="24" height="72" rx="2"/>
    <circle cx="170" cy="66" r="3" fill="var(--text)"/>
    <circle cx="170" cy="248" r="3" fill="var(--text)"/>
    <text x="144" y="161" text-anchor="end" class="th" stroke="none" fill="var(--text)">R</text>
  </g>
  <path d="M365 171 A116 116 0 0 1 597 171" stroke="var(--border)" stroke-width="9"/>
  <path d="M365 171 V159 M481 48 V62 M597 171 V159"/>
  <path d="M365 171 A116 116 0 0 1 597 171" stroke="var(--info)" stroke-width="2.5"/>
  <line id="met-pointer" x1="481" y1="171" x2="481" y2="65" stroke="var(--accent)" stroke-width="4"/>
  <circle cx="481" cy="171" r="6" fill="var(--accent)" stroke="none"/>
</g>
<g class="th" text-anchor="middle">
  <text x="285" y="162">G</text>
  <text x="365" y="197">0</text>
  <text x="481" y="33">__HALF_SCALE__</text>
  <text x="597" y="197">__FULL_SCALE__</text>
  <text x="481" y="191">mA</text>
  <text id="met-deflection" x="481" y="213">I</text>
  <text id="met-scale" x="481" y="234">U</text>
</g>
"""

_VA_WIRING = """
<g stroke="var(--text)" stroke-width="2.3" fill="none">
  <path d="M167 66 H177 M217 66 H285 V120 M285 192 V248"/>
  <rect x="273" y="120" width="24" height="72" rx="2"/>
  <circle cx="197" cy="66" r="20" stroke="var(--info)"/>
  <path id="met-vlead" d="M158 66 V136"/>
  <circle id="met-vtap" cx="158" cy="66" r="3" fill="var(--text)"/>
  <circle cx="158" cy="156" r="20" stroke="var(--accent)"/>
  <path d="M158 176 V248"/>
  <circle cx="158" cy="248" r="3" fill="var(--text)"/>
  <g id="met-lower">
    <path d="M101 95 H158 M101 95 V120 M101 192 V248"/>
    <rect x="89" y="120" width="24" height="72" rx="2"/>
    <circle cx="101" cy="248" r="3" fill="var(--text)"/>
    <circle cx="158" cy="95" r="3" fill="var(--text)"/>
    <text x="81" y="210" text-anchor="middle" class="th" fill="var(--text)" stroke="none">R₂</text>
  </g>
</g>
<g class="th" text-anchor="middle">
  <text x="197" y="72">A</text>
  <text x="158" y="162">V</text>
  <text id="met-device" x="250" y="162">Rₓ</text>
</g>
"""
_COMPARE = """
<g stroke="var(--border)" stroke-width="1.5" fill="none">
  <path d="M368 115 V121 H596 V115 M482 116 V121"/>
  <path d="M368 203 V209 H596 V203 M482 204 V209"/>
  <path d="M596 84 V210" stroke-dasharray="2 6"/>
</g>
<rect id="met-reference" x="368" y="91" width="152" height="20" rx="4" fill="var(--info)"/>
<rect id="met-observed" x="368" y="179" width="132" height="20" rx="4" fill="var(--accent)"/>
<g class="th">
  <text id="met-true" x="368" text-anchor="start" y="73">R</text>
  <text id="met-read" x="368" text-anchor="start" y="161">U/I</text>
  <text id="met-error" x="482" text-anchor="middle" y="246">ΔR</text>
</g>
"""
_SOURCE_LINE = """
<g fill="none" stroke="var(--text)" stroke-width="2">
  <path d="M382 45 V239 H603 M586 239 V245"/>
  <path id="met-ideal" d="M382 68 L586 239" stroke-dasharray="6 5" stroke="var(--text-2)"/>
  <path id="met-fit" d="M382 68 L586 239" stroke="var(--info)" stroke-width="3.5"/>
  <path id="met-cross" d="M382 158 H485 V239" stroke-dasharray="4 4" stroke="var(--accent)"/>
  <circle id="met-point" cx="485" cy="158" r="6" fill="var(--accent)" stroke="none"/>
</g>
<g class="th" text-anchor="middle">
  <text x="382" y="30">U / V</text>
  <text x="368" y="259">0</text>
  <text x="484" y="287">I / mA</text>
  <text id="met-eaxis" x="373" y="73" text-anchor="end">E</text>
  <text id="met-iaxis" x="586" y="264">I</text>
  <text id="met-slope" x="512" y="37">r</text>
</g>
"""


_RANGE_JS = """
  function update(m,R,g,E){
    var volts=m==='range_v',parallel=R*g/(R+g),I=E/(200+parallel);
    var coil=1000*(volts?E/(R+g):I*R/(R+g));
    var full=__FULL_SCALE__,amps=full/1000,ratio=coil/full;
    var limit=volts?num(amps*(R+g),full===1&&(R+g)%10!==0?3:2)+' V':num(full*(1+g/R),2)+' mA';
    var a=Math.PI*Math.min(ratio,1),over=ratio>1+1e-8;
    show('met-shunt',!volts);
    txt('met-top',volts?'R':'200 Ω');
    txt('met-bottom',volts?'U = '+num(E,2)+' V':'I = '+num(1000*I,2)+' mA');
    txt('met-deflection',say('表头电流 ','Coil ')+num(coil,2)+' mA');
    txt('met-scale',over?say('超出量程','Over range'):say('量程 ','Range ')+limit);
    ln('met-pointer',481,171,481-106*Math.cos(a),171-106*Math.sin(a));
    attrs('met-pointer',{stroke:over?'var(--risk)':'var(--accent)'});
    attrs('met-scale',{fill:over?'var(--risk)':'var(--text)'});
    txt('met-one',say('满偏电压 ','Coil limit ')+num(amps*g,full===1&&g%10!==0?3:2)+' V');
    txt('met-two',say('改装量程 ','Range ')+limit);
    txt('met-three',say('满偏比例 ','Deflection ')+num(ratio*100,1)+'%');
    txt('met-formula',volts?'Uₘ = '+num(amps,3)+' A × (Rɢ + R) = '+limit:'Iₘ = '+full+' mA × (1 + Rɢ / R) = '+limit);
    txt('met-note',over?say('表针已经到头。先降低电动势，再比较读数。','The pointer has reached its stop. Lower the EMF before comparing readings.'):
      volts?say('串联时电流相同。表头到达满偏，多出的电压降落在附加电阻上。',
        'Series elements carry the same current. The added resistor takes the extra voltage.'):
      say('并联时电压相同。分流电阻越小，流过表头的电流占比越低。',
        'Both branches have the same voltage. A smaller shunt diverts a larger share of the current.'));
  }
"""

_VA_JS = """
  function update(m,R,x,E){
    var inner=m==='va_inner',div=m==='va_divider',lower=210-R;
    var branch=inner?x+2:x,other=div?lower:1000,load=branch*other/(branch+other);
    // The ammeter reads only the load when the voltage lead splits off before it.
    var loadOnly=inner||div;
    var total=E/(R+load+(loadOnly?0:2)),U=total*load,I=loadOnly?U/branch:total;
    var observed=div?U:U/I,reference=div?E*lower/210:x;
    var err=100*(observed/reference-1),k=228/Math.max(observed,reference);
    var unit=div?' V':' Ω';
    taps(loadOnly,div);
    txt('met-device','Rₓ');
    txt('met-top',div?'R₁':'R');
    txt('met-bottom',div?'R₂ = '+num(lower,0)+' Ω':'Rₐ = 2 Ω   Rᵥ = 1 kΩ');
    attrs('met-reference',{width:reference*k});
    attrs('met-observed',{width:observed*k});
    txt('met-true',(div?say('空载 ','No load '):say('真值 ','Actual '))+num(reference,2)+unit);
    txt('met-read',(div?say('接入负载 ','Loaded '):'U/I = ')+num(observed,2)+unit);
    txt('met-error',(div?say('电压变化 ','Change '):say('相对误差 ','Error '))+(err>0?'+':'')+num(err,2)+'%');
    readings(U,I);
    txt('met-three',div?'R₁ + R₂ = 210 Ω':'U/I = '+num(observed,2)+' Ω');
    txt('met-formula',div?'U = E × (R₂ ∥ Rₓ) / [R₁ + (R₂ ∥ Rₓ)]':
      (inner?'Rₓ = U/I − Rₐ':'Rₓ = U / (I − U/Rᵥ)')+' = '+num(x,2)+' Ω');
    txt('met-note',div?say('负载与下段电阻并联，使下段等效电阻减小。试着把负载电阻调大，再比较两条读数。',
        'The load is in parallel with the lower section. Increase the load resistance and compare the two voltages.'):
      inner?say('电压表还测入了电流表的压降，因此直接算出的电阻偏大。','The voltage includes the drop across the ammeter, so the resistance reads high.'):
      say('电流表还计入了流过电压表的电流，因此直接算出的电阻偏小。','The ammeter includes the current through the voltmeter, so the resistance reads low.'));
  }
"""

_SOURCE_JS = """
  function update(m,R,r,E){
    var ideal=m==='emf_ideal',terminal=m==='emf_source';
    // Terminal lead: the measured current excludes the voltage branch.
    // Load lead: the ammeter reads both branches, and its resistance adds to r.
    var factor=terminal?1000/(1000+r):1,emf=E*factor;
    var fitted=terminal?r*factor:r+(ideal?0:2);
    var effective=ideal?R:terminal?R+2:R*1000/(R+1000);
    var I=emf/(fitted+effective),U=I*effective;
    taps(terminal,false);
    txt('met-device','R');
    txt('met-top','r');
    txt('met-bottom',ideal?'Rₐ = 0   Rᵥ → ∞':'Rₐ = 2 Ω   Rᵥ = 1 kΩ');
    var sx=204*r/E,sy=171/E,X=382+sx*I,Y=239-sy*U;
    draw('met-fit','M'+pt(382,239-sy*emf)+' L'+pt(382+sx*emf/fitted,239));
    draw('met-cross','M'+pt(382,Y)+' H'+X+' V239');
    dot('met-point',X,Y);
    txt('met-eaxis',num(E,1));
    txt('met-iaxis',num(1000*E/r,1));
    txt('met-slope','r′ = '+num(fitted,2)+' Ω');
    readings(U,I);
    txt('met-three',ideal?'1/I = '+num(1/I,2)+' A⁻¹':'E′ = '+num(emf,3)+' V');
    txt('met-formula','U = '+num(emf,3)+' V − '+num(fitted,2)+' Ω × I');
    txt('met-note',ideal?say('横轴读数换成安培再算斜率。把 U = IR 代入直线方程，得 1/I = (R + r)/E。',
        'Convert mA to A for the slope. Substitute U = IR to get 1/I = (R + r)/E.'):
      terminal?say('电流表没有测到电压表支路。截距与斜率绝对值都会按同一比例减小。',
        'The voltmeter current bypasses the ammeter. Both the intercept and the slope magnitude shrink by the same factor.'):
      say('电流表测到总电流。图线上读出的内阻还包括电流表的 2 Ω，纵轴截距保持不变。',
        'The ammeter reads the total current. Its 2 Ω adds to the fitted resistance. The intercept is unchanged.'));
  }
"""


_METER_EVENTS = """
  function taps(beforeAmmeter,divider){
    show('met-lower',divider);
    draw('met-vlead',beforeAmmeter?'M158 66 V136':'M238 66 V100 H158 V136');
    dot('met-vtap',beforeAmmeter?158:238,66);
  }
  function readings(U,I){
    txt('met-one','U = '+num(U,3)+' V');
    txt('met-two','I = '+num(1000*I,3)+' mA');
  }
  var connection=segment('met-connection',render);
  function render(){
    var m=connection.value(),R=val('met-rv'),x=val('met-rx'),E=val('met-emf');
    txt('met-rvv',num(R,1)+' Ω');
    txt('met-rxv',num(x,1)+' Ω');
    txt('met-ev',num(E,2)+' V');
    txt('met-var-label',m==='va_divider'?say('滑片上段 R₁','Upper part R₁'):m.indexOf('va_')===0?say('限流 R','Series R'):
        m.indexOf('emf_')===0?say('负载 R','Load R'):say('附加 R','Added R'));
    update(m,R,x,E);
    syncTracks();
  }
  controls('met-rv met-rx met-emf','met-reset',render,function(){connection.reset();});
"""


def build_meter(mode: str, params: dict[str, Any]) -> str:
    group = mode.partition("_")[0]
    title, conditions = _TITLES[group]
    controls = _seg_group("met-connection", "切换接法", _MODES[group], mode)
    rv = _safe_float(params.get("r_var"), 100.0, 10.0, 200.0)
    rx = _safe_float(params.get("r_x"), 100.0, 10.0, 200.0)
    e = _safe_float(params.get("e_volt"), 3.0, 1.5, 6.0)
    circuit, script, adjustable, device = {
        "range": (_RANGE_FIGURE, _RANGE_JS, "附加电阻", "表头内阻"),
        "va": (_VA_WIRING + _COMPARE, _VA_JS, "变阻器", "待测电阻"),
        "emf": (_VA_WIRING + _SOURCE_LINE, _SOURCE_JS, "负载电阻", "电源内阻"),
    }[group]
    rv_max, e_min, e_step = 200, 1.5, 0.1
    if group == "range":
        # Installed packs still contain the old 1.5 V supply. Match the complete
        # authored preset so a custom circuit or the 2 V → 2.5 V lesson stays intact.
        intro = meter_lesson("h_phys.u07.t03.s1")
        use_intro = intro is not None and all(params.get(k) == v for k, v in intro.items())
        full_ma = 1 if use_intro else 10
        if use_intro:
            # Keep the pointer at 75%. Allow the 2.9 kΩ series resistor in the follow-up.
            conditions, e = _INTRO_CONDITIONS, 0.15
            rv_max, e_min, e_step = 3000, 0.01, 0.01
        circuit = circuit.replace("__FULL_SCALE__", str(full_ma)).replace(
            "__HALF_SCALE__", f"{full_ma / 2:g}"
        )
        script = script.replace("__FULL_SCALE__", str(full_ma))

    body = f"""<section class="ctrl-bar">
  {controls}
  <label for="met-rv"><span id="met-var-label">{adjustable}</span> <strong id="met-rvv">{rv:g} Ω</strong>
    <input class="lk-slider" id="met-rv" type="range" min="10" max="{rv_max}" step="1" value="{rv}" aria-label="{adjustable}"></label>
  <label for="met-rx"><span>{device}</span> <strong id="met-rxv">{rx:g} Ω</strong>
    <input class="lk-slider" id="met-rx" type="range" min="10" max="200" step="1" value="{rx}" aria-label="{device}"></label>
  <label for="met-emf">E <strong id="met-ev">{e:g} V</strong>
    <input class="lk-slider" id="met-emf" type="range" min="{e_min}" max="6" step="{e_step}" value="{e}" aria-label="电源电动势"></label>
  <button type="button" id="met-reset" data-go="reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <span class="lk-kpi" id="met-one"></span>
  <span class="lk-kpi" id="met-two"></span>
  <span class="lk-kpi" id="met-three"></span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 308" role="img" aria-label="实验接线和测量结果">
      <title>{title}</title>
      <desc>{conditions}</desc>
      {_defs_4layer_extra("met", 640, 308)}
      <g data-s="1" fill="var(--text)">
        <path d="M322 18 V292" stroke="var(--border)" stroke-width="1.5"/>
        {_WIRING}{circuit}
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span><span id="met-formula"></span></figcaption>
  <p class="lab-conditions" id="met-note"></p>
</figure>"""
    return _experiment(
        _LABELS,
        params,
        register="instrument",
        title=title,
        subtitle=conditions,
        body_html=body,
        script_js=script + _METER_EVENTS,
    )
