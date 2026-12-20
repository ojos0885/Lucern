"""Offline junior physics labs for power, lamps, and magnetic fields.

Keep the assumptions visible. These are idealized comparisons, never instructions
for operating electrical equipment. All SVG IDs are scoped to one kit document.
"""

from __future__ import annotations

from html import escape
import json
from typing import Any

from ..shell import _defs_4layer_extra, _doc, _safe_int, _seg_group, _slider


def _range(key: str, name: str, value: int, low: int, high: int, step: int = 1) -> str:
    control = _slider(key, name, key + "-out", str(value), low, high, value, name, step)
    return control.replace("<input ", f'<input data-param="{key}" ', 1)


def _switch(key: str, name: str, items: list[tuple[str, str]], value: str) -> str:
    if value not in dict(items):
        value = items[0][0]
    control = _seg_group(key, name, items, value)
    return control.replace("<div ", f'<div data-param="{key}" ', 1)


def _label(
    x: int, y: int, text: str, *, key: str = "", anchor: str = "middle", tone: str = "text"
) -> str:
    target = f' id="{key}"' if key else ""
    return (
        f'<text{target} x="{x}" y="{y}" text-anchor="{anchor}" font-size="14" '
        f'fill="var(--{tone})">{escape(text)}</text>'
    )


def _panel(
    en: bool,
    title: str,
    cue: str,
    notes: list[str],
    controls: str,
    readings: list[tuple[str, str]],
    svg: str,
    js: str,
    labels: dict[str, tuple[str, str]],
) -> str:
    reset = "Reset" if en else "重置"
    keys = "".join(
        f'<span class="lk-kpi">{escape(name)} <b id="{key}"></b></span>' for key, name in readings
    )
    body = f"""<section class="ctrl-bar">{controls}
<button type="button" data-go="reset" id="lab-reset" aria-label="{reset}">{reset}</button></section>
<div class="lk-kpi-bar" aria-live="polite">{keys}</div>
<figure id="fig-1" class="ve-steps" data-start="1">
<div class="frame"><svg class="ve-svg" viewBox="0 0 640 338" role="img" aria-label="{escape(title)}">
<title>{escape(title)}</title><desc id="lab-desc">{escape(cue)}</desc>
{_defs_4layer_extra("lab", 640, 338)}{svg}
</svg></div>
<figcaption aria-live="polite"><span class="fig-n"></span><span id="lab-why"></span></figcaption>
<details class="ve-notes"><summary>{"Model and limits" if en else "模型假设与适用范围"}</summary>
<ol class="ve-cap">{"".join("<li>" + escape(note) + "</li>" for note in notes)}</ol></details>
</figure>"""
    words = {key: pair[1 if en else 0] for key, pair in labels.items()}
    script = (
        "(function(){'use strict';const msg="
        + json.dumps(words, ensure_ascii=False)
        + ";\n"
        + _SETUP
        + js
        + _BIND
    )
    return _doc(
        register="instrument",
        title=title,
        subtitle=cue,
        body_html=body,
        script_js=script,
        lang="en" if en else "zh",
    )


_SETUP = """
const el=k=>document.getElementById(k);
const txt=(k,v)=>{el(k).textContent=String(v);};
const attr=(k,a,v)=>el(k).setAttribute(a,String(v));
const value=k=>Number(el(k).value);
const selected=k=>el(k).querySelector('button[aria-pressed="true"]').value;
function readout(key,v){txt(key+'-out',v);attr(key,'aria-valuetext',v);}
function say(v){txt('lab-why',v);txt('lab-desc',v);}
function choose(group,target){
  for(const b of group.querySelectorAll('button'))b.setAttribute('aria-pressed',String(b===target));
}
"""

_BIND = """
const sliders=Array.from(document.querySelectorAll('input.lk-slider'));
const groups=Array.from(document.querySelectorAll('.lk-seg'));
const starts=groups.map(group=>group.querySelector('button[aria-pressed="true"]'));
for(const group of groups){
  for(const button of group.querySelectorAll('button')){
    button.addEventListener('click',()=>{choose(group,button);draw();});
  }
}
for(const control of sliders)control.addEventListener('input',draw);
el('lab-reset').addEventListener('click',()=>{
  groups.forEach((group,i)=>choose(group,starts[i]));
  for(const s of sliders)s.value=s.defaultValue;
  for(const s of sliders)s.dispatchEvent(new Event('input',{bubbles:true}));
  draw();
});
draw();
})();"""


def build_power_energy(params: dict[str, Any]) -> str:
    en = params.get("_language") == "en"
    power = _safe_int(params.get("power_w"), 1500, 100, 3000)
    minutes = _safe_int(params.get("minutes"), 20, 1, 60)
    efficiency = _safe_int(params.get("efficiency"), 80, 50, 100)
    options = [
        ("meter", "Meter" if en else "看电表"),
        ("heat", "Heater" if en else "电热挡位"),
        ("kettle", "Kettle" if en else "烧水"),
        ("load", "Total load" if en else "总负载"),
    ]
    stages = [
        ("series", "Series" if en else "串联"),
        ("single", "A only" if en else "只接 A"),
        ("parallel", "Parallel" if en else "并联"),
    ]
    controls = (
        _switch("task", "Experiment" if en else "选择实验", options, params.get("task", "meter"))
        + _range("power_w", "Power" if en else "功率", power, 100, 3000)
        + _switch(
            "stage",
            "Heater elements" if en else "发热电阻接法",
            stages,
            params.get("stage", "single"),
        )
        + _range("minutes", "Time" if en else "通电时间", minutes, 1, 60)
        + _range("efficiency", "Efficiency" if en else "热效率", efficiency, 50, 100)
    )
    svg = f"""<g data-s="1">
<path d="M64 36V272H426" stroke="var(--text-2)" fill="none" stroke-width="1.5"/>
{_label(35, 26, "P / W")}{_label(419, 319, "t / min")}
{"".join(_label(54, 277 - 72 * i, str(i * 1000), anchor="end") for i in range(4))}
{"".join(_label(64 + i * 90, 295, str(i * 15), key=f"pe-x{i}") for i in range(5))}
<path d="M64 56H424M64 128H424M64 200H424M154 56V272M244 56V272M334 56V272M424 56V272"
 stroke="var(--border-bright)" stroke-dasharray="3 5" opacity="0.6" fill="none"/>
</g><g data-s="2">
<rect id="pe-area" x="64" y="164" width="120" height="108" fill="var(--accent)" fill-opacity="0.20"/>
<path id="pe-edge" d="M64 164H184V272" fill="none" stroke="var(--accent)" stroke-width="2.5"/>
<circle id="pe-dot" cx="184" cy="164" r="4" fill="var(--accent)"/>
<path id="pe-limit" d="M64 113.6H424" stroke="var(--risk)" stroke-dasharray="6 4" stroke-width="2" visibility="hidden"/>
{_label(249, 26, "Area = energy" if en else "矩形面积表示电能", tone="accent")}
</g><g data-s="3">
<rect x="441" y="45" width="188" height="226" rx="10" fill="var(--accent-dim)"/>
{"".join(_label(535, 76 + i * 34, "", key=f"pe-{i}", tone="accent" if i in (1, 3, 5) else "text") for i in range(6))}
</g>"""
    return _panel(
        en,
        "How fast, and how much?" if en else "功率和电能，哪个会随时间翻倍？",
        "Double the time at the same power. Which side of the rectangle changes?"
        if en
        else "保持功率不变，把时间调为原来的两倍。看矩形哪条边变长了。",
        [
            "Constant power. With time in minutes, divide the area in W·min by 60,000 to get kWh."
            if en
            else "功率恒定。横轴用分钟，面积的单位是瓦分。除以 60 000 才是千瓦时。",
            "Illustration only. A 220 V resistive load, a 1,200 pulse/kWh meter and an example 10 A limit."
            if en
            else "仅作模型比较。设纯电阻负载接在 220 V 下，电表每千瓦时发出 1 200 次脉冲。10 A 是本题给的示例上限。",
            "The kettle heats 1 kg of water from 20 to 100 °C, then switches off. No boiling stage."
            if en
            else "烧水情境取 1 kg 水，比热容为 4 200 J/(kg·℃)。从 20 ℃ 加热到 100 ℃ 即停，不计算汽化。",
        ],
        controls,
        [("pe-p", "P"), ("pe-t", "t"), ("pe-e", "E")],
        svg,
        _POWER_JS,
        _POWER_LABELS,
    )


_POWER_LABELS = {
    "boilCue": (
        "先保持效率不变，提高功率。烧开同一壶水，时间和电能各怎样变化？",
        "Raise the power at fixed efficiency. What changes for the same kettle of water: time, energy, or both?",
    ),
    "heatCue": (
        "电压不变，试着切换三种接法。哪一种最费电？",
        "Try all three connections at the same voltage. Which uses the most energy in the same time?",
    ),
    "loadCue": (
        "把功率调到虚线上方。缩短时间能让电流降到题设上限以内吗？",
        "Move power above the dashed line. Does a shorter time bring current below the limit?",
    ),
    "totalR": ("等效电阻", "Equivalent R"),
    "heatNote": (
        "电压都是 220 V。两段发热丝并联时，总电阻比单接 A 还小，总功率反而更大。",
        "All three settings use 220 V. In parallel the resistance drops below A alone, so total power rises.",
    ),
    "toWater": ("水吸收的热量", "Heat to water"),
    "energyIn": ("输入电能", "Energy in"),
    "boilingTime": ("到沸点用时", "Time to boil"),
    "kettleNote": (
        "水要吸收的热量固定。效率不变时，提高功率只会缩短时间。调高效率，所需电能才会减少。",
        "The water needs a fixed amount of heat. More power saves time at fixed efficiency. Higher efficiency saves energy.",
    ),
    "exampleLimit": ("示例上限", "Example limit"),
    "totalCurrent": ("总电流", "Total current"),
    "comparison": ("与上限比较", "Comparison"),
    "over": ("超出上限", "Over limit"),
    "at": ("恰好达到上限", "At limit"),
    "below": ("低于上限", "Below limit"),
    "loadNote": (
        "虚线标出题设上限。并联负载的功率相加，通电时间缩短也不会降低通电时的总电流。模型不判断实物用电安全。",
        "The dashed line marks the given limit. Parallel loads add. Shortening the time does not lower the current. This model cannot certify wiring safety.",
    ),
    "start": ("起始读数", "Start"),
    "end": ("结束读数", "End"),
    "pulses": ("等效脉冲数", "Pulse equivalent"),
    "meterNote": (
        "每千瓦时对应 1 200 次脉冲。用末读数减初读数，得到这段时间的用电量，约为 {value} kJ。",
        "At 1,200 pulses per kWh, subtract the starting reading from the final one. This interval used about {value} kJ.",
    ),
    "meterStart": ("保持功率不变", "Double the time"),
}

_POWER_JS = """
const subtitle=document.querySelector('.kit-head .kit-sub');
const meterCue=subtitle?subtitle.textContent:'';
const useCues=meterCue.startsWith(msg.meterStart);
function draw(){
  const task=selected('task'),heat=task==='heat',kettle=task==='kettle',load=task==='load';
  if(useCues)subtitle.textContent=kettle?
    msg.boilCue:
    heat?msg.heatCue:
    load?msg.loadCue:meterCue;
  const stage=selected('stage'),eta=value('efficiency')/100;
  const resistance=stage==='series'?145.2:stage==='single'?48.4:96.8/3;
  const p=heat?48400/resistance:value('power_w');
  const seconds=kettle?336000/(eta*p):value('minutes')*60;
  const kwh=p*seconds/3600000;
  const scale=seconds>3600?Math.ceil(seconds/3600):1;
  el('power_w').parentElement.style.display=heat?'none':'';
  el('stage').style.display=heat?'':'none';
  el('minutes').parentElement.style.display=kettle?'none':'';
  el('efficiency').parentElement.style.display=kettle?'':'none';
  readout('power_w',value('power_w')+' W');
  readout('minutes',value('minutes')+' min');
  readout('efficiency',value('efficiency')+'%');
  const watts=p.toFixed(heat&&stage==='series'?1:0)+' W';
  const duration=(seconds/60).toFixed(kettle?2:0)+' min';
  txt('pe-p',watts);txt('pe-t',duration);txt('pe-e',Number(kwh.toPrecision(4))+' kWh');
  const w=seconds/10/scale,h=p*0.072;
  for(let i=1;i<=4;i++)txt('pe-x'+i,15*i*scale);
  attr('pe-area','width',w);attr('pe-area','height',h);attr('pe-area','y',272-h);
  attr('pe-edge','d','M64 '+(272-h)+'h'+w+'V272');
  attr('pe-dot','cx',64+w);attr('pe-dot','cy',272-h);
  attr('pe-limit','visibility',load?'visible':'hidden');
  let rows,reason;
  if(heat){
    rows=['A · 48.4 Ω','B · 96.8 Ω',msg.totalR,Number(resistance.toFixed(2))+' Ω','P = U² / R',watts];
    reason=msg.heatNote;
  }else if(kettle){
    rows=[msg.toWater,'336 kJ',msg.energyIn,(336/eta).toFixed(1)+' kJ',
      msg.boilingTime,duration];
    reason=msg.kettleNote;
  }else if(load){
    const over=p>2200;
    rows=[msg.exampleLimit,'10 A · 2200 W',msg.totalCurrent,(p/220).toFixed(3)+' A',
      msg.comparison,over?msg.over:p===2200?msg.at:msg.below];
    reason=msg.loadNote;
  }else{
    rows=[msg.start,'128.4000 kWh',msg.end,(128.4+kwh).toFixed(4)+' kWh',
      msg.pulses,Number((kwh*1200).toFixed(2))];
    reason=msg.meterNote.replace('{value}',Number((p*seconds/1000).toPrecision(5)));
  }
  rows.forEach((v,i)=>txt('pe-'+i,v));
  say(reason);
}
"""


def build_lamp_pair(params: dict[str, Any]) -> str:
    en = params.get("_language") == "en"
    voltage = _safe_int(params.get("decivolts"), 60, 0, 120)
    controls = (
        _switch(
            "wiring",
            "Lamp circuit" if en else "灯泡接法",
            [
                ("series", "Series" if en else "串联"),
                ("parallel", "Parallel" if en else "并联"),
                ("single", "A only" if en else "只接 A"),
            ],
            params.get("wiring", "series"),
        )
        + _switch(
            "model",
            "Model" if en else "电阻模型",
            [
                ("fixed", "Fixed R" if en else "恒阻近似"),
                ("warm", "Filament" if en else "灯丝升温"),
            ],
            params.get("model", "fixed"),
        )
        + _switch(
            "lamp_b",
            "Lamp B" if en else "灯 B 铭牌",
            [("six", "B · 6 V / 1.5 W"), ("four", "B · 4 V / 1 W")],
            params.get("lamp_b", "six"),
        )
        + _range("decivolts", "Source" if en else "电源电压", voltage, 0, 120)
    )
    bulbs = "".join(
        f'<g id="lp-{k}" transform="translate({x} 65)">'
        f'<circle id="lp-{k}-light" r="22" fill="var(--accent)" fill-opacity="0.2"/>'
        '<circle r="22" stroke="var(--text)" stroke-width="2" fill="none"/>'
        '<path d="M-15 -15L15 15M-15 15L15 -15" stroke="var(--text)" stroke-width="1.6"/>'
        + _label(-37, -9, k.upper(), tone="accent" if k == "a" else "info")
        + "</g>"
        for k, x in (("a", 111), ("b", 253))
    )
    table = "".join(
        _label(42, 164 + row * 31, label, anchor="start", tone="text-2")
        + _label(153, 164 + row * 31, "", key=f"lp-a{row}", tone="accent")
        + _label(274, 164 + row * 31, "", key=f"lp-b{row}", tone="info")
        for row, label in enumerate(("Rated" if en else "铭牌", "U", "I", "P", "R"))
    )
    svg = f"""<g data-s="1">
<path d="M32 65H89M133 65H231M275 65H334" id="lp-wire" fill="none" stroke="var(--text-2)" stroke-width="2"/>
<path d="M32 65v51H172M186 116H334V65M172 100v32M186 107v18" fill="none" stroke="var(--text)" stroke-width="2"/>
{_label(156, 107, "+")}{_label(201, 107, "−")}{bulbs}
</g><g data-s="2">{table}
<path d="M33 176H335M34 266H335" stroke="var(--border-bright)" stroke-dasharray="4 4"/>
</g><g data-s="3">
<path d="M392 33V275H608" stroke="var(--text)" stroke-width="1.5" fill="none"/>
<path d="M392 45H608M392 160H608M500 45V275M608 45V275" stroke="var(--border-bright)"
 stroke-dasharray="3 4" opacity="0.6" fill="none"/>
{_label(384, 25, "I / A")}{_label(369, 51, "1.0")}{_label(369, 165, "0.5")}{_label(383, 294, "0")}
{_label(500, 294, "6")}{_label(608, 294, "12")}{_label(508, 319, "U / V")}
<path id="lp-path-a" stroke="var(--accent)" stroke-width="2.5" fill="none"/>
<path id="lp-path-b" stroke="var(--info)" stroke-width="2.5" stroke-dasharray="6 3" fill="none"/>
<circle id="lp-mark-a" r="5" fill="var(--accent)" stroke="var(--surface)" stroke-width="1.5"/>
<rect id="lp-mark-b" width="9" height="9" fill="var(--info)" stroke="var(--surface)" stroke-width="1.5"/>
{_label(473, 25, "● A", tone="accent")}{_label(555, 25, "■ B", tone="info")}
</g>"""
    return _panel(
        en,
        "Two lamps, two operating points" if en else "串联和并联，哪盏灯的实际功率更大？",
        "Keep the source at 6 V. Change the wiring, then compare U, I and P for each lamp."
        if en
        else "保持电源为 6 V，切换接法。先看两灯哪个量相同，再读它们各自的实际功率。",
        [
            "Ideal source and wires. Markers show operating points. Brightness is a power cue, not a photometric prediction."
            if en
            else "电源和导线均理想化。图上的点是工作点。灯泡着色仅提示功率大小，不能据此定量比较光通量。",
            "The teaching curve uses U / Uᵣ = 0.4 q + 0.6 q², where q = I / Iᵣ. Both models pass through the rated point."
            if en
            else "升温示意曲线取 U / 额定电压 = 0.4q + 0.6q²，其中 q 是实际电流与额定电流之比。两模型都经过额定点。",
            "Overrated points are mathematical extrapolations. Do not try them on real lamps."
            if en
            else "超额定区只显示数学外推，真实灯泡可能损坏，请勿照做。",
        ],
        controls,
        [
            ("lp-total", "Total power" if en else "总功率"),
            ("lp-max", "Rated limit" if en else "额定条件下的电源上限"),
        ],
        svg,
        _LAMP_JS,
        _LAMP_LABELS,
    )


_LAMP_LABELS = {
    "single": (
        "只接 A 时，电源电压就是灯 A 的端电压。在图中读出同一个点的电压和电流，再相乘。",
        "A is alone. Multiply its voltage and current at the same operating point.",
    ),
    "series": (
        "串联时两点等高，电流相同。灯 B 的额定电流较小，先达到上限。",
        "Series means equal current. B reaches its rated current first.",
    ),
    "parallel": (
        "并联时两点在同一条竖线上，端电压相等。比较两灯的电流就能比较实际功率。",
        "Parallel means equal voltage. The lamp drawing more current uses more power.",
    ),
    "aboveRating": ("已超出额定范围，数值仅为外推。", "Above rating. Values are extrapolated. "),
}

_LAMP_JS = """
function draw(){
  const wiring=selected('wiring'),warm=selected('model')==='warm',u=value('decivolts')/10;
  const series=wiring==='series',single=wiring==='single';
  const a={k:'a',v:6,i:0.5},b={k:'b',v:selected('lamp_b')==='four'?4:6,i:0.25};
  const drop=(lamp,i)=>{const q=i/lamp.i;return lamp.v*(warm?0.4*q+0.6*q*q:q);};
  const current=(lamp,v)=>{
    const f=v/lamp.v;
    return lamp.i*(warm?(2*f)/(0.4+Math.sqrt(0.16+2.4*f)):f);
  };
  readout('decivolts',u.toFixed(1)+' V');
  let i=0;
  if(series&&u>0){
    let lo=0,hi=1;
    for(let step=0;step<40;step++){
      i=(lo+hi)/2;
      if(drop(a,i)+drop(b,i)>u)hi=i;else lo=i;
    }
  }
  const limit=series?drop(a,b.i)+b.v:single?a.v:Math.min(a.v,b.v);
  const active=lamp=>lamp===a||!single;
  const va=series?drop(a,i):u,vb=single?0:series?drop(b,i):u;
  const ia=series?i:current(a,va),ib=series?i:current(b,vb);
  attr('lp-wire','d',series?'M32 65H89M133 65H231M275 65H334':
    single?'M32 65H161M205 65H334':'M32 65V28H100M144 28H334V78H144M100 78H32V65');
  attr('lp-a','transform',series?'translate(111 65)':single?'translate(183 65)':'translate(122 28)');
  attr('lp-b','transform',series?'translate(253 65)':'translate(122 78)');
  attr('lp-b','visibility',single?'hidden':'visible');
  for(const lamp of [a,b]){
    const k=lamp.k,v=lamp===a?va:vb,amp=lamp===a?ia:ib,p=v*amp;
    const vals=[lamp.v+' V · '+(lamp.v*lamp.i)+' W',v.toFixed(2)+' V',amp.toFixed(3)+' A',
      p.toFixed(3)+' W',amp>0?(v/amp).toFixed(1)+' Ω':'—'];
    vals.forEach((v,j)=>txt('lp-'+k+j,(active(lamp)||j===0)?v:'—'));
    const marker='lp-mark-'+k;
    attr(marker,'visibility',active(lamp)?'visible':'hidden');
    attr('lp-path-'+k,'visibility',active(lamp)?'visible':'hidden');
    attr('lp-'+k+'-light','fill-opacity',Math.min(0.85,p/4));
    attr('lp-'+k+'-light','fill',v>lamp.v+1e-8?'var(--risk)':'var(--accent)');
    let d='';
    for(let j=0;j<=120;j++)d+=(j?'L':'M')+(392+1.8*j)+' '+(275-230*current(lamp,j/10));
    attr('lp-path-'+k,'d',d);
    attr(marker,lamp===a?'cx':'x',392+18*v-(lamp===a?0:4.5));
    attr(marker,lamp===a?'cy':'y',275-230*amp-(lamp===a?0:4.5));
  }
  txt('lp-total',(va*ia+vb*ib).toFixed(3)+' W');
  txt('lp-max',limit.toFixed(2)+' V');
  const over=u>limit+1e-8;
  el('lp-max').style.color=over?'var(--risk)':'';
  const cue=single?msg.single:
    series?msg.series:
      msg.parallel;
  say((over?msg.aboveRating:'')+cue);
}
"""


def build_coil_field(params: dict[str, Any]) -> str:
    en = params.get("_language") == "en"
    controls = (
        _switch(
            "source",
            "Field source" if en else "磁场来源",
            [
                ("magnet", "Bar magnet" if en else "条形磁铁"),
                ("coil", "Coil" if en else "螺线管"),
                ("relay", "Relay" if en else "继电器"),
            ],
            params.get("source", "coil"),
        )
        + _switch(
            "probe",
            "Compass" if en else "磁针位置",
            [
                ("above", "Above" if en else "上方"),
                ("left", "Left" if en else "左端外"),
                ("right", "Right" if en else "右端外"),
            ],
            params.get("probe", "above"),
        )
        + _switch(
            "sense",
            "Right end" if en else "从右端看",
            [
                ("ccw", "Counterclockwise" if en else "逆时针"),
                ("cw", "Clockwise" if en else "顺时针"),
            ],
            params.get("sense", "ccw"),
        )
        + _range(
            "current_ma",
            "Current" if en else "电流",
            _safe_int(params.get("current_ma"), 200, 0, 500),
            0,
            500,
        )
        + _range(
            "turns",
            "Turns" if en else "匝数",
            _safe_int(params.get("turns"), 100, 50, 300),
            50,
            300,
        )
        + _switch(
            "core",
            "Core" if en else "铁芯",
            [("air", "Air" if en else "无铁芯"), ("iron", "Iron" if en else "有铁芯")],
            params.get("core", "air"),
        )
    )
    windings = "".join(
        f'<path d="M{x} 132l-13 65" stroke="var(--border-bright)" stroke-width="3" stroke-linecap="round"/>'
        for x in range(125, 304, 20)
    )
    svg = f"""<g data-s="1">
<g id="mf-flux" stroke="var(--info)" stroke-width="1.7" fill="none">
<path d="M76 164C-17 164 6 45 204 45S425 164 332 164H76
M76 164C-17 164 6 283 204 283S425 164 332 164"/>
<path d="M76 164C-1 164 72 94 204 94S409 164 332 164
M76 164C-1 164 72 234 204 234S409 164 332 164" opacity="0.65"/>
<g id="mf-arrows" fill="var(--info)" stroke="none">
<path d="M205 94l11 -5v10zM205 234l11 -5v10z"/>
</g></g>
<rect id="mf-bar" x="76" y="136" width="256" height="57" rx="7" stroke="var(--text-2)" fill="var(--surface)"/>
<g id="mf-wire">{windings}</g>
{_label(94, 170, "", key="mf-left")}{_label(314, 170, "", key="mf-right")}
<path id="mf-inner" d="M166 165H240M229 158L240 165L229 172" fill="none" stroke="var(--accent)" stroke-width="3"/>
</g><g data-s="2">
<g id="mf-compass"><circle cx="204" cy="45" r="30" fill="var(--surface)" stroke="var(--border-bright)"/>
<g id="mf-needle">
<path d="M176 45L204 38V52Z" fill="var(--accent)"/><path d="M232 45L204 38V52Z" fill="var(--info)"/>
</g>
{_label(162, 34, "N", key="mf-n", tone="accent")}</g>
{_label(204, 316, "", key="mf-caption", tone="text-2")}
</g><g data-s="3">
<path d="M421 27V315" fill="none" stroke="var(--border-bright)" stroke-dasharray="2 6"/>
{_label(530, 36, "", key="mf-side")}
<circle cx="530" cy="112" r="54" stroke="var(--border-bright)" fill="var(--accent-dim)"/>
<path id="mf-current" d="M572 112A42 42 0 1 0 530 154M521 147L530 154L519 159"
 stroke="var(--accent)" stroke-width="3" stroke-linejoin="round" fill="none"/>
{_label(530, 118, "", key="mf-end", tone="accent")}
{_label(530, 195, "", key="mf-sense")}
<g id="mf-switch">
<path d="M451 262H499M556 262H609" stroke="var(--text-2)" stroke-width="2.5"/>
<path id="mf-contact" d="M499 262L556 244" stroke="var(--accent)" stroke-linecap="round" stroke-width="4"/>
<circle cx="499" cy="262" r="5" fill="var(--text-2)"/><circle cx="556" cy="262" r="5" fill="var(--text-2)"/>
{_label(530, 227, "Load circuit" if en else "独立工作回路", tone="text-2")}
</g><g id="mf-strength">
<path d="M450 251H610" stroke="var(--border)" stroke-width="10"/>
<rect id="mf-fill" x="450" y="246" width="80" height="10" rx="4" fill="var(--info)"/>
</g>
{_label(530, 299, "", key="mf-result")}
</g>"""
    return _panel(
        en,
        "Which way does the compass point?" if en else "换个位置，磁针的 N 极指向哪边？",
        "Move the compass from above to either end. Follow the external field lines to check its north tip."
        if en
        else "把小磁针从上方移到磁极外侧。沿外部磁感线走一走，核对磁针 N 极的指向。",
        [
            "The lines show direction. The winding sketch does not count turns. The compass ignores other fields."
            if en
            else "磁感线表示方向。图中线圈只作示意，实际匝数看滑块。忽略其他磁场对小磁针的影响。",
            "Illustrative strength index = turns × current in A. An iron core doubles the index in this example only."
            if en
            else "示意强度取匝数乘电流的安培数。本题用有铁芯时指标加倍来演示增强效果，不代表实际磁感应强度。",
            "The normally open contact closes at an index of 40 or more. This simplified relay has no hysteresis."
            if en
            else "示例继电器使用常开触点，指标达到 40 即吸合。这里不考虑磁滞。",
        ],
        controls,
        [
            ("mf-a", "Right pole" if en else "右端磁极"),
            ("mf-b", "Compass N" if en else "磁针 N 极"),
        ],
        svg,
        _FIELD_JS,
        _FIELD_LABELS,
    )


_FIELD_LABELS = {
    "left": ("向左", "Left"),
    "right": ("向右", "Right"),
    "unknown": ("方向未定", "Undetermined"),
    "fromRight": ("从右端看", "From the right"),
    "permanent": ("条形磁铁", "Bar magnet"),
    "zero": ("电流为零", "No current"),
    "counterclockwise": ("电流逆时针", "Counterclockwise"),
    "clockwise": ("电流顺时针", "Clockwise"),
    "northTip": ("磁针 N 极沿当地磁场方向", "The north tip follows the local field"),
    "noField": ("示意模型中没有其他外磁场", "No other field in this model"),
    "outside": ("外部由 N 指向 S", "Outside: N to S"),
    "closed": ("触点闭合", "Closed"),
    "open": ("触点断开", "Open"),
    "index": ("示意强度 ", "Index "),
    "magnetNote": (
        "从右边的 N 极出发，沿外面的磁感线回到左边的 S 极。磁铁内部的箭头朝相反方向。",
        "Follow the field from N to S outside the magnet. Inside it returns from S to N.",
    ),
    "relayNote": (
        "当前指标为 {value}，达到 40 时触点闭合。只反转电流会改变磁极，不改变这里的吸合状态。",
        "Index {value}. The contact closes at 40. Reversing the current swaps the poles but leaves the contact state unchanged.",
    ),
    "offNote": (
        "切断电流后，理想线圈的磁场消失，无法用它判断磁针的指向。",
        "At zero current the ideal coil produces no field to orient the compass.",
    ),
    "coilNote": (
        "用右手四指顺着线圈的电流方向弯曲。拇指指向 N 极，对照管内箭头检查判断。",
        "Curl your right fingers with the current around the coil. Your thumb points to the north pole, along the field inside.",
    ),
}

_FIELD_JS = """
function draw(){
  const mode=selected('source'),bar=mode==='magnet',relay=mode==='relay';
  const rightN=bar||selected('sense')==='ccw',iron=selected('core')==='iron';
  const ma=value('current_ma'),turns=value('turns'),index=ma*turns*(iron?2:1)/1000;
  const live=bar||ma>0,closed=index>=40;
  const show=(k,on)=>attr(k,'visibility',on?'visible':'hidden');
  for(const k of ['sense','core'])el(k).style.display=bar?'none':'';
  for(const k of ['turns','current_ma'])el(k).parentElement.style.display=bar?'none':'';
  readout('turns',turns);readout('current_ma',ma+' mA');
  const probe=selected('probe'),pointsLeft=probe==='above'?rightN:!rightN;
  show('mf-flux',live);show('mf-inner',live);show('mf-needle',live);show('mf-n',live);
  attr('mf-compass','transform',probe==='above'?'':probe==='left'?'translate(-167 119)':'translate(163 119)');
  attr('mf-n','x',probe==='above'?(pointsLeft?162:246):204);
  attr('mf-n','y',probe==='above'?34:9);
  show('mf-wire',!bar);show('mf-current',!bar&&live);
  show('mf-switch',relay);show('mf-strength',!bar&&!relay);
  attr('mf-bar','fill',bar||iron?'var(--accent-dim)':'var(--surface)');
  attr('mf-arrows','transform',rightN?'':'rotate(180 204 164)');
  attr('mf-needle','transform',pointsLeft?'':'rotate(180 204 45)');
  attr('mf-inner','transform',rightN?'':'rotate(180 204 165)');
  attr('mf-current','transform',rightN?'':'translate(1060 0) scale(-1 1)');
  attr('mf-fill','width',160*index/300);
  attr('mf-contact','d',closed?'M499 262L556 262':'M499 262L556 244');
  const pole=live?(rightN?'N':'S'):'—';
  txt('mf-a',pole);txt('mf-left',live?(rightN?'S':'N'):'—');txt('mf-right',pole);
  txt('mf-b',live?(pointsLeft?msg.left:msg.right):msg.unknown);
  txt('mf-side',msg.fromRight);txt('mf-end',pole);
  txt('mf-sense',bar?msg.permanent:!live?msg.zero:
    rightN?msg.counterclockwise:msg.clockwise);
  txt('mf-caption',live?msg.northTip:
    msg.noField);
  txt('mf-result',bar?msg.outside:relay?
    (closed?msg.closed:msg.open):msg.index+Number(index.toFixed(3)));
  say(bar?msg.magnetNote:
    relay?msg.relayNote.replace('{value}',Number(index.toFixed(3))):
    !live?msg.offNote:
      msg.coilNote);
}
"""
