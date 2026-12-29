"""Shared interaction handlers and authored captions for linear algebra experiments."""

from __future__ import annotations

from functools import cache
import json
from pathlib import Path
from typing import Any


def _interactive(draw: str) -> str:
    """Bind the actual initial controls, including KC-specific defaults."""
    return (
        r"""(function(){
const el = id => document.getElementById(id);
const text = (id, value) => { el(id).textContent = value; };
const set = (id, attrs) => {
  const node = typeof id==='string' ? el(id) : id;
  for(const [k,v] of Object.entries(attrs)) node.setAttribute(k,v);
};
const numeric = id => Number(el(id).value);
const fmt = (v,n=2) => (Math.abs(v)*Math.pow(10,n)<.5 ? 0 : v).toFixed(n);
const sliders = Array.from(document.querySelector('.ctrl-bar').querySelectorAll('input'));
const initialValues = sliders.map(s=>s.value);
const group = document.querySelector('.lk-seg');
const initial = group.querySelector('button[aria-pressed="true"]').getAttribute('data-val');
let mode = initial;
function draw(){
  for (const b of group.querySelectorAll('button')) b.setAttribute('aria-pressed',String(b.getAttribute('data-val')===mode));
"""
        + draw
        + r"""
  for (const s of sliders){
    const v=el(s.id+'v') || s.parentNode.querySelector('strong');
    if(v) s.setAttribute('aria-valuetext',v.textContent);
    s.style.setProperty('--pct',100*(+s.value-s.min)/(s.max-s.min)+'%');
  }
}
group.addEventListener('click',e=>{
  const b=e.target.closest('button');
  if(b){mode=b.getAttribute('data-val');draw();}
});
sliders.forEach(s=>s.addEventListener('input',draw));
document.querySelector('[data-go="reset"]').addEventListener('click',()=>{
  mode=initial;
  sliders.forEach((s,i)=>{s.value=initialValues[i];});
  draw();
});
draw();
})();"""
    )


def _kit_english() -> dict[str, Any]:
    """Read only packaged, authored labels. The template ID is a dictionary key."""
    path = Path(__file__).resolve().parents[2] / "subjects" / "u_linalg" / "kit_en.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _bilingual_script(script: str, template_id: str, lesson: dict[str, Any]) -> str:
    """Set English copy before attaching controls without altering any sibling view."""
    book = _kit_english()
    view = book["templates"][template_id]
    texts = view["texts"].copy()
    for key, selector in (("title_zh", "head title, .kit-head h1"), ("subtitle_zh", ".kit-sub")):
        caption = lesson.get(key)
        if isinstance(caption, str) and caption in book["headings"]:
            texts[selector] = book["headings"][caption]
    messages = [view["labels"], texts, view["aria"]]
    copy = json.dumps(messages, ensure_ascii=False).replace("<", "\\u003c")
    return (
        """(function(){
var inEnglish = document.documentElement && document.documentElement.lang === 'en';
if (inEnglish) {
  var copy = """
        + copy
        + """;
  document.querySelectorAll('.ctrl-bar label').forEach(function(label, i) {
    var text = copy[0][i];
    if (!text) return;
    Array.from(label.childNodes).forEach(function(child) {
      if (child.nodeType === 3 || (child.nodeType === 1 && child.matches('i,sub'))) child.remove();
    });
    if (label.querySelector('input[type=checkbox]')) label.append(' ' + text);
    else label.prepend(text + ' ');
  });
  Object.keys(copy[1]).forEach(function(selector) {
    var lines = copy[1][selector];
    document.querySelectorAll(selector).forEach(function(node, i) {
      var line = Array.isArray(lines) ? lines[i] : lines;
      if (!line) return;
      var figureNumber = node.querySelector('.fig-n');
      node.textContent = line;
      if (figureNumber) node.prepend(figureNumber);
    });
  });
  Object.keys(copy[2]).forEach(function(selector) {
    var node = document.querySelector(selector);
    if (node) node.setAttribute('aria-label', copy[2][selector]);
  });
}
"""
        + script
        + "\n})();"
    )
