"""High school biology diagrams, shared controls and topic comparisons.

The numeric views use the same equations for labels and geometry. Topic
comparisons link the course metadata to the corresponding
offline explanations, keeping the 9 public Kit v2 template IDs stable.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import lru_cache
import gzip
from html import escape
import json
import re
from typing import Any

from ..shell import (
    _defs_4layer,
    _doc,
    _js_str,
    _parse_flag,
    _safe_float,
    _safe_int,
    _safe_str,
    _seg_group,
    _slider,
)
from .h_chem_kit_text import _book, bilingual, localized_document

H_BIO_G6_TEMPLATE_IDS: tuple[str, ...] = (
    "bio_membrane_transport_enzyme_v1",
    "bio_population_ecosystem_flow_v1",
)


# Keep the selected button and the displayed model state in sync on every
# click, range change and reset. Values stay in the DOM, never in markup.
_UI = """
(function () {
  'use strict';
  function el(id) { return document.getElementById(id); }
  function text(id, value) { el(id).textContent=String(value); }
  function attr(id, key, value) { el(id).setAttribute(key,String(value)); }
  function show(id, yes) { el(id).style.display=yes?'':'none'; }
  function select(id, value) {
    el(id).querySelectorAll('button').forEach(function(b){
      b.setAttribute('aria-pressed',String(b.getAttribute('data-val')===value));
    });
  }
  function value(id) {
    const b=Array.from(el(id).querySelectorAll('button')).find(b=>b.getAttribute('aria-pressed')==='true');
    return b?b.getAttribute('data-val'):el(id).value;
  }
  function bind(segments, sliders, reset, draw) {
    const initial={};
    segments.forEach(function(id){
      initial[id]=value(id);
      el(id).querySelectorAll('button').forEach(function(b){
        b.addEventListener('click',function(){
          select(id,b.getAttribute('data-val')); draw(id);
        });
      });
    });
    sliders.forEach(function(id){
      initial[id]=el(id).value;
      ['input','change'].forEach(type=>el(id).addEventListener(type,()=>draw(id)));
    });
    el(reset).addEventListener('click',function(){
      segments.forEach(id=>select(id,initial[id]));
      sliders.forEach(id=>{el(id).value=initial[id];});
      draw('reset');
    });
    draw('initial');
  }
"""


def _panel(
    prefix: str,
    register: str,
    title: str,
    subtitle: str,
    controls: str,
    kpis: list[tuple[str, str]],
    svg: str,
    caption: str,
    notes: tuple[str, str, str],
    script: str,
    *,
    height: int = 380,
    detail: str = "",
) -> str:
    values = "".join(
        f'<span class="lk-kpi" id="{key}">{escape(label)}</span>' for key, label in kpis
    )
    items = "".join(f"<li>{escape(line)}</li>" for line in notes)
    body = f"""<section class="ctrl-bar">
{controls}
<button type="button" id="{prefix}-reset" data-go="reset" aria-label="重置">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">{values}</div>
<figure id="fig-1" class="ve-steps" data-start="1">
<div class="frame">
<svg class="ve-svg" viewBox="0 0 640 {height}" role="img" aria-label="{escape(title)}">
<title>{escape(title)}</title><desc>{escape(subtitle)}</desc>
{_defs_4layer(prefix)}
<rect width="640" height="{height}" rx="12" fill="var(--surface)" stroke="var(--border)"/>
<rect width="640" height="{height}" rx="12" fill="url(#{prefix}-dots)"/>
{svg}
</svg>
</div>
<figcaption><span class="fig-n"></span>{escape(caption)}</figcaption>
{detail}
<ol class="ve-cap">{items}</ol>
</figure>"""
    return _doc(
        register=register,
        title=title,
        subtitle=subtitle,
        body_html=body,
        script_js=_UI + script + "\n})();",
    )


@lru_cache(maxsize=1)
def _topic_cards(
    _generation: int,
) -> dict[tuple[str, str], tuple[dict[str, Any], list[dict[str, Any]], int]]:
    """Index the two curated display names only. Parameters never form paths."""
    from deeptutor.learning.atlas.offline_tutor_store import resolve_pack_file

    feynman_path = resolve_pack_file("feynman", "h_bio.jsonl.gz")
    wb_path = resolve_pack_file("whiteboard_frames", "h_bio.jsonl.gz")
    if feynman_path is None or wb_path is None:
        return {}
    try:
        with gzip.open(feynman_path, "rt", encoding="utf-8") as f:
            lessons = {r["sub_kc_id"]: r for r in map(json.loads, f)}
        catalog: dict[tuple[str, str], tuple[dict[str, Any], list[dict[str, Any]], int]] = {}
        with gzip.open(wb_path, "rt", encoding="utf-8") as f:
            for chapter in map(json.loads, f):
                records = [lessons[k] for k in chapter["sub_kc_ids"] if k in lessons]
                for i, lesson in enumerate(records):
                    catalog[lesson["name_zh"], chapter["topic_name_zh"]] = (chapter, records, i)
        return catalog
    except (OSError, EOFError, json.JSONDecodeError, KeyError):
        return {}


def _topic_words(
    chapter: dict[str, Any], records: list[dict[str, Any]], data: list[list[str]]
) -> dict[str, str]:
    """Attach the authored lesson by immutable KC ID, including sibling tabs."""
    book = _book("h_bio")
    subject = book.get("captions", {})
    topic = chapter["topic_name_zh"]
    labels = book.get("cards", {}).get(topic)
    if not labels or topic not in subject:
        return {}
    points = labels["points"]
    nodes = chapter["declarative_micro_chart"]["data"]["nodes"][1:]
    if len(records) != len(nodes):
        return {}
    words = {
        "选择知识点": "Choose a concept",
        "切换解释角度": "Choose a view",
        "原理": "Principle",
        "反例与条件": "Examples and limits",
        "适用条件": "Conditions",
        "随堂问答": "Quick check",
        "本节知识点": "Concepts in this topic",
        "核对答案": "Show answer",
        "收起答案": "Hide answer",
        "重置": "Reset",
        topic: subject[topic],
    }
    terms = {}
    for node, record, row in zip(nodes, records, data, strict=True):
        point = points.get(record["sub_kc_id"].removeprefix("h_bio."))
        title = subject.get(row[0])
        if not point or not title:
            return {}
        terms[row[0]] = terms[node["name"]] = point["term"]
        words[row[0]] = title
        # Some buttons abbreviate the full lesson title for a narrow card.
        words[node["name"]] = title if row[0] == node["name"] else point["term"]
        words[node["label"]] = point["criterion"]
        command, _, symbol = node["symbol_latex"].partition("{")
        if command == r"\text" and symbol.endswith("}"):
            words[symbol[:-1]] = point["term"]
        for key, value in zip(("idea", "boundary", "prompt", "answer"), row[1:], strict=True):
            words[value] = point[key]

    card = chapter["formula_anatomy_card"]
    words[card["problem_it_solves_zh"]] = labels["question"]
    words[card["intuition_one_liner_zh"]] = labels["intuition"]
    # The counterexample is also one point's boundary. Reuse that entry so a
    # summary cannot overwrite the explanation on the corresponding tab.
    bridge = card["prev_next_bridge_zh"]
    references = re.findall("“([^”]+)”", bridge)
    if len(references) == 3 and all(name in terms for name in references):
        first, last, check = (terms[name] for name in references)
        words[bridge] = f"Compare “{first}” with “{last}”. Use “{check}” to check your reasoning."
    return words


def _topic_view(params: dict[str, Any], register: str) -> str | None:
    """Use the topic's own concept map where no quantitative model applies.

    A binding must match both the KC and the topic. A free-form request to
    rename a native simulation still uses that simulation.
    """
    title, topic = params.get("title_zh"), params.get("subtitle_zh")
    if not isinstance(title, str) or not isinstance(topic, str):
        return None
    from deeptutor.learning.atlas.offline_tutor_store import pack_generation

    found = _topic_cards(pack_generation()).get((title, topic))
    if not found:
        return None
    chapter, records, current = found
    card = chapter["formula_anatomy_card"]
    fields = chapter["declarative_micro_chart"]["data"]["nodes"][1:]
    count = len(fields)
    labels = [f["name"] for f in fields]
    controls = _seg_group(
        "bc-point", "选择知识点", [(str(i), label) for i, label in enumerate(labels)], str(current)
    )
    controls += _seg_group(
        "bc-side",
        "切换解释角度",
        [("idea", "原理"), ("boundary", "反例与条件"), ("example", "随堂问答")],
        "idea",
    )
    # Use the topic diagram’s term and criterion, both in short, complete phrases.
    drawing = []
    for i, field in enumerate(fields):
        x = (i + 0.5) * 640 / count
        w = 640 / count - 16
        # The metadata stores plain terms inside a text command. SVG accepts
        # the term, and a descriptive name is safer for other formula types.
        command, _, term = field["symbol_latex"].partition("{")
        rows = [
            term[:-1] if command == r"\text" and term.endswith("}") else field["name"],
            field["label"],
        ]
        drawing.append(f"""<g data-s="2">
<path id="bc-link-{i}" d="M320 64 Q320 88 {x} 114" fill="none" stroke="var(--border-bright)" stroke-width="2"/>
<rect id="bc-cell-{i}" x="{x - w / 2}" y="115" width="{w}" height="100" rx="10" stroke="var(--info)" fill="url(#bc-g-info)"/>
<text class="th" x="{x}" y="141" text-anchor="middle">{i + 1:02d}</text>""")
        for j, row in enumerate(rows):
            drawing.append(
                f'<text class="{"ts" if j else "t"} lk-halo" x="{x}" y="{166 + 26 * j}" text-anchor="middle">{escape(row)}</text>'
            )
        drawing.append("</g>")
    svg = f"""<g data-s="1">
<rect x="136" y="12" width="368" height="52" rx="12" fill="url(#bc-g-acc)" stroke="var(--accent)"/>
<text id="bc-view" class="th lk-halo" x="320" y="45" text-anchor="middle">本节知识点</text>
</g>{"".join(drawing)}
<g data-s="3"><rect id="bc-focus" x="30" y="225" width="80" height="5" rx="2" fill="var(--accent)"/></g>"""
    data = []
    for record in records:
        example = record["why_invent_zh"].partition("为例，")[-1]
        q, mark, answer = example.rpartition("？")
        data.append(
            [
                record["name_zh"],
                record["intuition_30s_zh"],
                record["boundary_counterexample_zh"],
                q + mark,
                answer,
            ]
        )
    detail = f"""<p id="bc-detail" aria-live="polite">{escape(data[current][1])}</p>
<button type="button" id="bc-check" aria-controls="bc-answer" aria-expanded="false" style="display:none">核对答案</button>
<p id="bc-answer" aria-live="polite"></p>"""
    js = (
        "const rows=JSON.parse("
        + _js_str(json.dumps(data, ensure_ascii=False))
        + ");"
        + """
  function answer(visible){
    const i=Number(value('bc-point'));
    text('bc-answer',visible?rows[i][4]+' '+rows[i][1]:'');
    text('bc-check',visible?'收起答案':'核对答案');
    attr('bc-check','aria-expanded',visible);
    show('bc-answer',visible);
  }
  el('bc-check').addEventListener('click',function(){
    answer(el('bc-check').getAttribute('aria-expanded')!=='true');
  });
  function draw(){
    const i=Number(value('bc-point')),side=value('bc-side'),isIdea=side==='idea';
    const idx={idea:1,boundary:2,example:3}[side];
    text('bc-current',rows[i][0]);
    text('bc-view',['','原理','适用条件','随堂问答'][idx]+' · '+(i+1)+' / '+rows.length);
    text('bc-detail',rows[i][idx]);
    show('bc-check',side==='example'); answer(false);
    attr('bc-focus','x',(i+0.5)*640/rows.length-40);
    rows.forEach(function(row,j){
      const focus=i===j, col=isIdea?'acc':'ok', tone=isIdea?'accent':'ok';
      attr('bc-cell-'+j,'stroke-width',focus?2.6:1);
      attr('bc-cell-'+j,'stroke',focus?'var(--'+tone+')':'var(--border)');
      attr('bc-cell-'+j,'fill',focus?'url(#bc-g-'+col+')':'var(--surface)');
      attr('bc-link-'+j,'stroke',focus?'var(--'+tone+')':'var(--border)');
    });
  }
  bind(['bc-point','bc-side'],[],'bc-reset',draw);
"""
    )
    html = _panel(
        "bc",
        register,
        title,
        topic,
        controls,
        [("bc-current", title)],
        svg,
        card["problem_it_solves_zh"],
        (
            card["intuition_one_liner_zh"],
            card["prev_next_bridge_zh"],
            card["top_trap"]["counterexample_zh"],
        ),
        js,
        height=244,
        detail=detail,
    )
    return localized_document(html, params, "h_bio", _topic_words(chapter, records, data))


def _choice(cid: str, label: str, options: list[tuple[str, str]], default: Any) -> str:
    chosen = _safe_str(default, options[0][0])
    return _seg_group(cid, label, options, chosen if chosen in dict(options) else options[0][0])


@bilingual("bio_membrane_transport_enzyme_v1")
def _build_bio_membrane_transport_enzyme(params: dict[str, Any]) -> str:
    if comparison := _topic_view(params, "instrument"):
        return comparison
    c = _safe_int(params.get("conc"), 50, 10, 100)
    temp = _safe_int(params.get("temp_c"), 37, 0, 80)
    ph = round(_safe_float(params.get("ph"), 7, 1, 11) * 2) / 2
    powered = str(_parse_flag(params.get("atp_on"), True)).lower()
    controls = _choice(
        "bte-mode",
        "曲线类型",
        [("transport", "跨膜运输"), ("enzyme_curve", "温度与酶活性"), ("inhibition", "酶抑制")],
        params.get("mode"),
    )
    controls += _choice(
        "bte-atp", "ATP 驱动的泵", [("true", "供给 ATP"), ("false", "停止供给")], powered
    )
    controls += _slider("bte-conc", "相对浓度", "bte-cv", str(c), 10, 100, c, "相对浓度")
    controls += '<div id="bte-env">'
    controls += _slider("bte-temp", "温度", "bte-tv", f"{temp} ℃", 0, 80, temp, "温度")
    controls += _slider("bte-ph", "pH", "bte-pv", f"{ph:g}", 1, 11, ph, "酸碱度", 0.5) + "</div>"
    lines = "".join(
        f"""
<g id="bte-series-{i}">
<line x1="{68 + 185 * i}" y1="30" x2="{96 + 185 * i}" y2="30" stroke="var(--{tone})" stroke-width="3"/>
<text id="bte-legend-{i}" class="t" x="{106 + 185 * i}" y="35">{label}</text>
<polyline id="bte-curve-{i}" fill="none" stroke="var(--{tone})" stroke-width="2.7" stroke-linejoin="round" points="60,260 61,260"/>
<circle id="bte-dot-{i}" cx="60" cy="260" r="5" stroke="var(--surface)" stroke-width="1.6" fill="var(--{tone})"/>
</g>"""
        for i, (tone, label) in enumerate(
            [("accent", "自由扩散"), ("info", "协助扩散"), ("risk", "主动运输")]
        )
    )
    svg = (
        """<g data-s="1">
<path d="M60 70 V260 H608" stroke="var(--text-2)" stroke-width="1.4" fill="none"/>
<path d="M60 170 H608 M60 80 H608" stroke="var(--border)" fill="none" stroke-dasharray="4 4"/>
<text id="bte-y" class="ts" x="60" y="60">相对速率</text>
<text class="ts" x="48" y="276">0</text>
<text id="bte-end" class="ts" x="600" y="277" text-anchor="middle">100</text>
<text id="bte-x" class="th" x="330" y="284">外侧相对浓度</text>
</g>
<g data-s="2"><path id="bte-guide" d="M330 72 V260" stroke="var(--border-bright)" stroke-dasharray="4 3"/>
"""
        + lines
        + """</g>
<g data-s="3">
<rect x="26" y="302" width="588" height="46" rx="8" stroke="var(--border)" fill="url(#bte-g-info)"/>
<text id="bte-note" class="th lk-halo" x="320" y="330">能量供应与转运蛋白</text>
</g>"""
    )
    script = """
  function draw(){
    const c=Number(value('bte-conc')), temp=Number(value('bte-temp')), pH=Number(value('bte-ph'));
    const mode=value('bte-mode'), membrane=mode==='transport', thermal=mode==='enzyme_curve';
    const pump=value('bte-atp')==='true';
    text('bte-cv',c); text('bte-tv',temp+' ℃'); text('bte-pv',pH);
    show('bte-env',thermal); show('bte-atp',membrane);
    const limit=thermal?80:100, current=thermal?temp:c;
    const X=v=>60+5.4*v*100/limit, Y=v=>260-18*v;
    const activity=t=>10*Math.exp(-Math.pow((t-37)/(t<37?24:13),2)-Math.pow((pH-7)/2.7,2))*c/(c+12);
    const series=membrane?[
      ['自由扩散',x=>0.09*x],['载体协助扩散',x=>8*x/(x+18)],['ATP 驱动的泵',x=>pump?6*x/(x+24):0]
    ]:thermal?[
      ['相对初速率',activity]
    ]:[
      ['无抑制剂',x=>10*x/(x+12)],['竞争性抑制',x=>10*x/(x+42)],['纯非竞争性抑制',x=>5*x/(x+12)]
    ];
    const rates=series.map(p=>p[1](current).toFixed(2));
    [0,1,2].forEach(function(i){
      show('bte-series-'+i,i<series.length);
      if(i>=series.length){
        text('bte-legend-'+i,'');
        attr('bte-curve-'+i,'points','60,260 61,260');
        attr('bte-dot-'+i,'cx',60); attr('bte-dot-'+i,'cy',260);
        return;
      }
      const fn=series[i][1], pts=[];
      for(let v=0;v<=limit;v++)pts.push(X(v)+','+Y(fn(v)));
      text('bte-legend-'+i,series[i][0]); attr('bte-curve-'+i,'points',pts.join(' '));
      attr('bte-dot-'+i,'cx',X(current)); attr('bte-dot-'+i,'cy',Y(fn(current)));
    });
    attr('bte-guide','d','M'+X(current)+' 72 V260');
    text('bte-x',membrane?'外侧相对浓度':thermal?'温度（℃）':'相对底物浓度');
    text('bte-end',limit);
    text('bte-k1',(membrane?'自由 / 协助 / 主动 ':thermal?'相对初速率 ':'对照 / 竞争 / 非竞争 ')+rates.join(' / '));
    text('bte-k2',membrane?(pump?'泵有能量供应':'泵停止转运'):thermal?'pH '+pH:'抑制剂浓度固定');
    text('bte-k3',membrane?'各曲线代表不同物质':'底物相对浓度 '+c);
    text('bte-note',membrane?(pump?'载体数目有限，转运会趋于饱和':'此泵停止，两种扩散仍可进行'):
      thermal?'比较同一种酶在不同温度下的初速率':'竞争性抑制不改变极限速率');
    text('bte-why',membrane?'两种扩散都顺浓度梯度，图中内侧浓度近于零。另一种溶质由消耗 ATP 的泵逆浓度梯度转入，内侧浓度高于整个横轴范围。':
      thermal?'每一点代表独立样本。本例酶在图示条件下的峰值约在 37 ℃，不能据此推断其他酶的最适温度，也不能推断受热变性后能恢复。':
      '比较同一种酶的三组资料。相同底物浓度下，纯非竞争性抑制组的初速率恰为对照的一半，竞争性抑制组与对照的差距随底物充分增加而缩小。');
  }
  bind(['bte-mode','bte-atp'],['bte-conc','bte-temp','bte-ph'],'bte-reset',draw);
"""
    return _panel(
        "bte",
        "instrument",
        "跨膜运输与酶促反应",
        "由曲线判断限制速率的因素",
        controls,
        [("bte-k1", "相对速率"), ("bte-k2", "条件"), ("bte-k3", "比较对象")],
        svg,
        "图中数值为教学模型的相对量，圆点标记所选条件。",
        (
            "自由扩散不需要转运蛋白。协助扩散依靠通道或载体，不需要细胞为这次扩散供能。",
            "主动运输需要能量。停止供氧与停止供给 ATP 是两个条件，细胞在缺氧时仍可能合成 ATP。",
            "酶降低反应的活化能。判读曲线要先核对横轴、纵轴和各组的控制条件。",
        ),
        script,
        height=365,
        detail='<p id="bte-why" aria-live="polite"></p>',
    )


@bilingual("bio_population_ecosystem_flow_v1")
def _build_bio_population_ecosystem_flow(params: dict[str, Any]) -> str:
    if comparison := _topic_view(params, "instrument"):
        return comparison
    r = _safe_float(params.get("r_rate"), 0.6, 0.2, 1.0)
    rate_step = 10.0 ** -max(2, len(str(r).partition(".")[2]))
    k = _safe_int(params.get("k_cap"), 600, 200, 1000)
    eff = _safe_int(params.get("eff_pct"), 15, 10, 20)
    controls = _choice(
        "pef-mode",
        "生态模型",
        [
            ("growth_js", "种群增长"),
            ("predator_prey", "捕食关系"),
            ("energy_pyramid", "能量金字塔"),
            ("carbon_cycle", "碳循环"),
        ],
        params.get("mode"),
    )
    controls += _slider(
        "pef-r", "内禀增长率 r", "pef-rv", str(r), 0.2, 1, r, "内禀增长率", rate_step
    )
    controls += _slider("pef-k", "容纳量 K", "pef-kv", str(k), 200, 1000, k, "环境容纳量")
    controls += _slider("pef-eff", "逐级传递效率", "pef-ev", f"{eff}%", 10, 20, eff, "传递效率")
    controls += _slider("pef-day", "观察时刻", "pef-dv", "5", 0, 32, 5, "观察时刻")
    controls += (
        '<div id="pef-csteps">'
        + _choice(
            "pef-carbon",
            "碳的去向",
            [("fix", "光合固定"), ("eat", "取食"), ("decay", "分解"), ("release", "呼吸释放")],
            "fix",
        )
        + "</div>"
    )
    levels = "".join(
        f"""<g>
<rect id="pef-bar-{i}" x="118" y="{249 - 65 * i}" width="330" height="50" rx="6" fill="url(#pef-g-{tone})" stroke="var(--{color})"/>
<text x="24" y="{279 - 65 * i}" class="t">{name}</text>
<text id="pef-j-{i}" x="605" y="{279 - 65 * i}" class="ts" text-anchor="end">同化量</text>
</g>"""
        for i, (name, tone, color) in enumerate(
            [
                ("生产者", "ok", "ok"),
                ("初级消费者", "info", "info"),
                ("次级消费者", "acc", "accent"),
                ("三级消费者", "risk", "risk"),
            ]
        )
    )
    carbon = "".join(
        f"""<g>
<rect x="{x - 72}" y="{y - 23}" width="144" height="46" rx="9" fill="url(#pef-g-info)" stroke="var(--info)"/>
<text class="th lk-halo" x="{x}" y="{y + 5}">{name}</text></g>"""
        for x, y, name in [
            (320, 48, "大气 CO₂"),
            (115, 160, "生产者"),
            (525, 160, "消费者"),
            (320, 268, "分解者"),
        ]
    )
    carbon += "".join(
        f'<path id="pef-arrow-{i}" d="{d}" fill="none" stroke="var(--info)" stroke-width="2" marker-end="url(#pef-ah-info)"/>'
        for i, d in enumerate(
            [
                "M247 41 Q115 33 115 134",
                "M190 160 H450",
                "M120 185 Q145 262 245 268",
                "M524 185 Q495 262 395 268",
                "M176 136 Q220 98 282 73",
                "M525 134 Q525 36 395 48",
                "M320 243 V75",
            ]
        )
    )
    svg = (
        """<g data-s="1" id="pef-plot">
<path d="M66 57 V280 H608" fill="none" stroke="var(--text-2)" stroke-width="1.5"/>
<text x="20" y="32" class="ts" id="pef-y">数量</text>
<text x="335" y="304" class="ts" text-anchor="middle">时间（相对单位）</text>
<text x="50" y="296" class="ts">0</text><text x="595" y="296" class="ts">32</text>
<path d="M154 27 h30" stroke="var(--accent)" stroke-width="3"/>
<text id="pef-name-a" class="t" x="197" y="32">J 型</text>
<path d="M355 27 h30" stroke="var(--info)" stroke-width="3"/>
<text id="pef-name-b" class="t" x="398" y="32">S 型</text>
<g id="pef-threshold">
<path d="M66 80 H600 M66 180 H600" stroke="var(--border-bright)" fill="none" stroke-dasharray="4 4"/>
<text class="ts" x="54" y="84" text-anchor="end">K</text><text class="ts" x="54" y="184" text-anchor="end">K/2</text>
<circle id="pef-peak" cx="150" cy="180" r="6" fill="var(--ok)"/>
</g>
<polyline id="pef-line-a" fill="none" stroke="var(--accent)" stroke-width="2.8" points="66,260 68,258"/>
<polyline id="pef-line-b" fill="none" stroke="var(--info)" stroke-width="2.8" points="66,260 68,258"/>
<path id="pef-now" d="M150 60 V280" stroke="var(--risk)" stroke-dasharray="5 4" fill="none"/>
<circle id="pef-track" cx="150" cy="180" r="5" fill="var(--info)" stroke="var(--surface)"/>
</g>
<g id="pef-energy" data-s="2" style="display:none">
<text class="th" x="320" y="29">各营养级同化量（kJ）</text>
"""
        + levels
        + """</g><g id="pef-cycle" data-s="2" style="display:none">"""
        + carbon
        + """</g>
<g data-s="3">
<rect x="32" y="320" width="576" height="44" rx="9" fill="url(#pef-g-ok)" stroke="var(--border)"/>
<text class="th lk-halo" x="320" y="347" id="pef-note">关注曲线的斜率</text></g>"""
    )
    script = """
  function draw(){
    const mode=value('pef-mode'), growth=mode==='growth_js', pred=mode==='predator_prey';
    const energy=mode==='energy_pyramid', cycle=mode==='carbon_cycle';
    const r=Number(value('pef-r')), K=Number(value('pef-k')), eff=Number(value('pef-eff')), t=Number(value('pef-day'));
    text('pef-rv',r); text('pef-kv',K); text('pef-ev',eff+'%'); text('pef-dv',t);
    const flows=[0,1,2,3].map(i=>6000*Math.pow(eff/100,i));
    const fmt=v=>(Math.round(v*10+1e-8)/10).toFixed(1);
    text('pef-k1','S 型 · K/2 = '+K/2);
    text('pef-k2','最大增长速率 '+fmt(r*K/4)+' 个体/单位时间');
    text('pef-k3','第四营养级 '+fmt(flows[3])+' kJ');
    show('pef-plot',growth||pred); show('pef-energy',energy); show('pef-cycle',cycle);
    show('pef-threshold',growth); show('pef-csteps',cycle);
    // Render hidden panels too, so reset always restores every panel.
    {
      const X=u=>66+534*u/32, Y=f=>280-200*f;
      const a=growth?u=>Math.exp(r*u)/10:u=>0.58+0.32*Math.sin(Math.PI*u/7);
      const b=growth?u=>1/(1+9*Math.exp(-r*u)):u=>0.43+0.23*Math.sin(Math.PI*(u-2)/7);
      function curve(fn){
        const pts=[];
        for(let i=0;i<=320;i++){
          const u=i/10, fraction=fn(u);
          if(fraction>1.13)break;
          pts.push(X(u)+','+Y(fraction));
        }
        return pts.join(' ');
      }
      attr('pef-line-a','points',curve(a)); attr('pef-line-b','points',curve(b));
      attr('pef-peak','cx',X(Math.log(9)/r)); attr('pef-now','d','M'+X(t)+' 58 V280');
      attr('pef-track','cx',X(t)); attr('pef-track','cy',Y(b(t)));
      text('pef-y',growth?'数量':'相对数量');
      text('pef-name-a',growth?'J 型':'猎物'); text('pef-name-b',growth?'S 型':'捕食者');
      if(growth||pred)text('pef-note',growth?'S 型数量 '+fmt(K*b(t))+' · 增长速率 '+fmt(r*K*b(t)*(1-b(t))):
        '猎物 '+fmt(100*a(t))+' · 捕食者 '+fmt(100*b(t)));
      if(growth||pred)text('pef-why',growth?'假设两群体初始数量都为 K 的十分之一。J 型曲线超出图框后仍按指数增长。S 型在绿点处斜率最大，此后增长速率下降。此刻 S 型的单位个体增长率为 '+(r*(1-b(t))).toFixed(3)+'，随密度上升而降低。':
        '两条曲线各按相对量绘制。本例中捕食者的峰值比猎物晚两个时间单位。先后顺序可提供线索，单凭这两条曲线无法确定种间关系。');
    }
    {
      flows.forEach(function(f,i){
        const width=330*Math.sqrt(f/6000);
        attr('pef-bar-'+i,'x',289-width/2); attr('pef-bar-'+i,'width',width);
        text('pef-j-'+i,fmt(f)+' kJ');
      });
      if(energy){
      text('pef-note','三次传递，每次按 '+eff+'% 计算');
      text('pef-why','同一时段内，生产者固定的能量为 6000 kJ。用下一营养级同化量除以上一营养级同化量求效率。为便于看到顶层，条宽按同化量的平方根缩放，比较数值请读右列。');
      }
    }
    {
      const row={
        fix:[[0],'光合作用','生产者把二氧化碳中的碳固定到有机物中。'],
        eat:[[1],'捕食食物链','碳主要以有机物形式沿食物链传递，分解者不列入这条捕食食物链。'],
        decay:[[2,3],'遗体、残体与排遗物','分解者利用有机物，其中一部分碳经呼吸作用回到非生物环境。'],
        release:[[4,5,6],'呼吸释放 CO₂','生产者、消费者和分解者都可通过呼吸作用释放二氧化碳。']
      }[value('pef-carbon')];
      for(let i=0;i<7;i++){
        const active=row[0].includes(i);
        attr('pef-arrow-'+i,'opacity',active?1:0.23); attr('pef-arrow-'+i,'stroke-width',active?3:1.6);
      }
      if(cycle){
      text('pef-note',row[1]); text('pef-why',row[2]+' 图中只列部分碳转移途径。物质可循环利用，能量沿食物链单向流动、逐级递减。');
      }
    }
  }
  bind(['pef-mode','pef-carbon'],['pef-r','pef-k','pef-eff','pef-day'],'pef-reset',draw);
"""
    return _panel(
        "pef",
        "instrument",
        "种群增长与生态系统的能量、物质",
        "对照曲线斜率、同化量和碳的去向",
        controls,
        [("pef-k1", "拐点"), ("pef-k2", "增长速率"), ("pef-k3", "同化量")],
        svg,
        "r 和 K 描述种群，传递效率用于另一份能量记录。观察时刻用于前两幅曲线图。",
        (
            "理想逻辑斯谛模型中，增长速率等于 rN(1−N/K)。除以 N 才是单位个体增长率。",
            "能量传递效率一般约为 10% 到 20%，计算时按题给条件取值。消费者粪便中的能量归入上一营养级同化量。",
            "群落与非生物环境之间的碳循环涉及多条路径。能量最终主要以热能形式散失。",
        ),
        script,
        detail='<p id="pef-why" aria-live="polite"></p>',
    )


def build_h_bio_g6_builders() -> dict[str, Callable[[dict[str, Any]], str]]:
    return {
        "bio_membrane_transport_enzyme_v1": _build_bio_membrane_transport_enzyme,
        "bio_population_ecosystem_flow_v1": _build_bio_population_ecosystem_flow,
    }


__all__ = ["H_BIO_G6_TEMPLATE_IDS", "build_h_bio_g6_builders"]
