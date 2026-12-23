"""Case comparisons for the junior biology and discrete math units.

Each case contains three or four observations, a reading cue and a conclusion. Only
curated content reaches the SVG. The selected row can also be read as text.
"""

from __future__ import annotations

import html
from typing import Any

from ..shell import _defs_4layer_extra, _doc, _js_str, _safe_int, _slider


def build_biology_cases(params: dict[str, Any]) -> str:
    from .biology_examples_a import CASES as cases_a
    from .biology_examples_b import CASES as cases_b

    return _board(params, {**cases_a, **cases_b}, "bio")


def build_discrete_cases(params: dict[str, Any]) -> str:
    from .discrete_examples_a import CASES as cases_a
    from .discrete_examples_b import CASES as cases_b

    return _board(params, {**cases_a, **cases_b}, "discrete")


def _board(params: dict[str, Any], cases: dict, subject: str) -> str:
    en = params.get("_language") == "en"
    lesson = cases.get(params.get("lesson"), cases["u01.t01.s1"])
    title, columns, takeaway, rows = lesson[int(en)]
    initial = _safe_int(params.get("row"), 1, 1, len(rows))
    label = "Example" if en else "选一行比较"
    reset = "Reset" if en else "重置"
    subtitle = (
        (
            "Compare the observations, then move the slider to explore why."
            if en
            else "先对比各行的变化，再拖动滑块查看原因。"
        )
        if subject == "bio"
        else (
            "Move the slider and follow the selected example from left to right."
            if en
            else "拖动滑块，从左到右读完高亮的例子。"
        )
    )
    prefix = "lc"
    x_pos = (106, 320, 534)
    width, height = 640, 106 + len(rows) * 63
    escape = html.escape
    controls = _slider(
        "lc-slider", label, "lc-index", f"{initial} / {len(rows)}", 1, len(rows), initial, label
    )
    controls = controls.replace("<input ", '<input data-param="row" ', 1)
    graphic = [
        _defs_4layer_extra(prefix, width, height),
        '<g data-s="1">',
        '<path d="M16 62 H624" stroke="var(--border-bright)" stroke-width="1.4"/>',
    ]
    for x, value in zip(x_pos, columns, strict=True):
        graphic.append(
            f'<text class="th" x="{x}" y="40" text-anchor="middle">{escape(value)}</text>'
        )
    graphic.extend(
        [
            '</g><g data-s="2">',
            f'<rect id="lc-active" x="11" y="{71 + (initial - 1) * 63}" width="618" height="53" rx="8" '
            'fill="var(--accent-dim)" stroke="var(--accent)" stroke-width="1.5"/>',
        ]
    )
    for i, row in enumerate(rows):
        cy = 98 + 63 * i
        if i:
            graphic.append(
                f'<path d="M24 {cy - 32} H616" stroke="var(--border)" stroke-width="1"/>'
            )
        for j, x in enumerate(x_pos):
            graphic.append(
                f'<text id="lc-cell-{i}-{j}" x="{x}" y="{cy + 5}" font-size="14" '
                f'fill="var(--text)" text-anchor="middle">{escape(row[j])}</text>'
            )
            if j < 2:
                graphic.append(
                    f'<path d="M{x + 98} {cy}h15m-5 -5l5 5 -5 5" fill="none" '
                    'stroke="var(--text-2)" stroke-linejoin="round" stroke-width="1.35"/>'
                )
        graphic.append(
            f'<rect data-lesson-row="{i + 1}" x="11" y="{cy - 27}" width="618" height="54" '
            'fill="transparent" style="cursor:pointer"/>'
        )
    graphic.append('</g><g data-s="3">')
    for i in range(len(rows)):
        x = 320 + (i - (len(rows) - 1) / 2) * 20
        fill = "accent" if i + 1 == initial else "border-bright"
        graphic.append(
            f'<circle id="lc-dot-{i}" cx="{x:g}" cy="{height - 15}" r="4" fill="var(--{fill})"/>'
        )
    graphic.append("</g>")
    row_text = [" · ".join(row[:3]) for row in rows]
    explanations = [row[3] for row in rows]
    body = f"""<section class="ctrl-bar">{controls}
      <button type="button" id="lc-reset" data-go="reset" aria-label="{reset}">{reset}</button>
    </section>
    <div class="lk-kpi-bar"><span class="lk-kpi" id="lc-sequence">{escape(row_text[initial - 1])}</span></div>
    <figure id="fig-1" class="ve-steps" data-start="1">
      <div class="frame">
        <svg class="ve-svg" viewBox="0 0 {width} {height}" role="img" aria-label="{escape(title)}">
          <title>{escape(title)}</title><desc>{escape(" / ".join(row_text))}</desc>
          {"".join(graphic)}
        </svg>
      </div>
      <figcaption aria-live="polite"><span class="fig-n"></span><span id="lc-why">{escape(explanations[initial - 1])}</span></figcaption>
      <details class="ve-notes"><summary>{"What to notice" if en else "比较时留意什么"}</summary>
        <ol class="ve-cap"><li>{escape(takeaway)}</li></ol>
      </details>
    </figure>"""
    sequence = ",".join(_js_str(v) for v in row_text)
    why = ",".join(_js_str(v) for v in explanations)
    script = (
        "(function(){var el=function(k){return document.getElementById('lc-'+k);};"
        f"var text=[{sequence}],explain=[{why}],initial={initial};"
        "var slider=el('slider');function draw(){var sel=Number(slider.value)-1;"
        "el('index').textContent=(sel+1)+' / '+text.length;"
        "slider.setAttribute('aria-valuetext',text[sel]);"
        "el('sequence').textContent=text[sel];el('why').textContent=explain[sel];"
        "el('active').setAttribute('y',String(71+63*sel));"
        "for(var i=0;i<text.length;i++){"
        "el('dot-'+i).setAttribute('fill',sel===i?'var(--accent)':'var(--border-bright)');"
        "for(var j=0;j<3;j++){var cell=el('cell-'+i+'-'+j);"
        "cell.setAttribute('font-weight',sel===i?'600':'400');"
        "cell.setAttribute('fill',sel===i&&j===2?'var(--accent)':'var(--text)');}}}"
        "slider.addEventListener('input',draw);slider.addEventListener('change',draw);"
        "document.querySelectorAll('[data-lesson-row]').forEach(function(row){"
        "row.addEventListener('click',function(){slider.value=row.getAttribute('data-lesson-row');"
        "slider.dispatchEvent(new Event('input',{bubbles:true}));});});"
        "el('reset').addEventListener('click',function(){slider.value=String(initial);draw();});draw();})();"
    )
    return _doc(
        register="paper" if subject == "bio" else "blueprint",
        title=title,
        subtitle=subtitle,
        body_html=body,
        script_js=script,
        lang="en" if en else "zh",
    )
