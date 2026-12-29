"""Lucern v1.1 Batch G1 black-box regression suite for Kit v2, lazy Atlas, diagrams_v2, and intl SVGs."""

from __future__ import annotations

import gzip
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from typing import Any

import pytest

from deeptutor.learning import whiteboard_compiler
from deeptutor.learning.atlas import offline_tutor_store as store
from deeptutor.learning.atlas.html_templates import (
    _BRIDGE_JS,
    _SHARED_CSS,
    G6_12_TEMPLATE_IDS,
    KIT_V2_TEMPLATE_IDS,
    TEMPLATE_BUILDERS,
    U_PROB_G2_TEMPLATE_IDS,
    render_visualizer_template,
)
from deeptutor.learning.atlas.kit_v2.registry import WAVE_B_6_TEMPLATE_IDS
from deeptutor.learning.whiteboard_compiler import compile_international_whiteboard_deck
from deeptutor.services.practice.step_scaffold_runtime import StepScaffoldRuntime
from tests.learning.test_kit_v2_79_catalog_and_bindings import (
    EXPECTED_EXTRA_15_IDS,
    EXPECTED_FIRST_64_IDS,
    EXPECTED_U_PROB_3_IDS,
)

_REPO_ROOT = Path(__file__).resolve().parents[3]
_DT_SRC = _REPO_ROOT / "dt-src"

# ── HTML -> JSON DOM serializer for Node V8 vm.Script execution ────────────────

_VOID_TAGS = frozenset({"meta", "link", "input", "br", "hr", "img", "source", "wbr"})


class _DomTreeBuilder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root: dict[str, Any] = {
            "tag": "document",
            "attrs": {},
            "text": "",
            "children": [],
        }
        self._stack: list[dict[str, Any]] = [self.root]
        self.scripts: list[str] = []
        self._in_script = False
        self._script_buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        ltag = tag.lower()
        attr_map = {k: ("" if v is None else str(v)) for k, v in attrs}
        if ltag == "script":
            self._in_script = True
            self._script_buf = []
            return
        node: dict[str, Any] = {
            "tag": ltag,
            "attrs": attr_map,
            "text": "",
            "children": [],
        }
        self._stack[-1]["children"].append(node)
        if ltag not in _VOID_TAGS:
            self._stack.append(node)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        ltag = tag.lower()
        attr_map = {k: ("" if v is None else str(v)) for k, v in attrs}
        if ltag == "script":
            return
        node: dict[str, Any] = {
            "tag": ltag,
            "attrs": attr_map,
            "text": "",
            "children": [],
        }
        self._stack[-1]["children"].append(node)

    def handle_endtag(self, tag: str) -> None:
        ltag = tag.lower()
        if ltag == "script":
            self._in_script = False
            self.scripts.append("".join(self._script_buf))
            self._script_buf = []
            return
        if ltag in _VOID_TAGS:
            return
        for idx in range(len(self._stack) - 1, 0, -1):
            if self._stack[idx]["tag"] == ltag:
                del self._stack[idx:]
                break

    def handle_data(self, data: str) -> None:
        if self._in_script:
            self._script_buf.append(data)
        elif self._stack:
            self._stack[-1]["text"] += data


def _parse_html_for_node(html: str) -> tuple[dict[str, Any], list[str], list[str]]:
    parser = _DomTreeBuilder()
    parser.feed(html)
    parser.close()
    tpl_scripts = [s for s in parser.scripts if "lucern-kit-height" not in s]
    bridge_scripts = [s for s in parser.scripts if "lucern-kit-height" in s]
    return parser.root, tpl_scripts, bridge_scripts


_NODE_HARNESS_JS = r"""
const fs = require('fs');
const vm = require('vm');

function makeNode(raw, parent) {
  const node = {
    tagName: String(raw.tag || 'div').toUpperCase(),
    _tag: String(raw.tag || 'div').toLowerCase(),
    attrs: Object.assign({}, raw.attrs || {}),
    _text: String(raw.text || ''),
    children: [],
    parentNode: parent || null,
    parentElement: parent || null,
    _listeners: {},
    namespaceURI: 'http://www.w3.org/2000/svg',
    style: (() => {
      const props = {};
      if (raw.attrs && raw.attrs.style) {
        for (const decl of String(raw.attrs.style).split(';')) {
          const idx = decl.indexOf(':');
          if (idx > 0) {
            const k = decl.slice(0, idx).trim();
            const v = decl.slice(idx + 1).trim();
            if (k) props[k] = v;
          }
        }
      }
      return {
        _props: props,
        setProperty(k, v) { this._props[k] = String(v); },
        getPropertyValue(k) { return this._props[k] || ''; },
        get display() { return Object.prototype.hasOwnProperty.call(this._props, 'display') ? this._props.display : ''; },
        set display(v) { this._props.display = String(v); },
        get visibility() { return this._props.visibility || ''; },
        set visibility(v) { this._props.visibility = String(v); },
        get opacity() { return this._props.opacity || ''; },
        set opacity(v) { this._props.opacity = String(v); },
        get cssText() { return Object.entries(this._props).map(([k, v]) => `${k}:${v}`).join(';'); },
        set cssText(v) {
          for (const k of Object.keys(this._props)) delete this._props[k];
          for (const decl of String(v).split(';')) {
            const idx = decl.indexOf(':');
            if (idx > 0) {
              const k = decl.slice(0, idx).trim();
              const val = decl.slice(idx + 1).trim();
              if (k) this._props[k] = val;
            }
          }
        },
      };
    })(),
    classList: {
      _set() { return new Set(String(node.attrs.class || '').split(/\s+/).filter(Boolean)); },
      add(c) { const s = this._set(); s.add(c); node.attrs.class = Array.from(s).join(' '); },
      remove(c) { const s = this._set(); s.delete(c); node.attrs.class = Array.from(s).join(' '); },
      toggle(c, force) {
        const s = this._set();
        const has = s.has(c);
        const next = force === undefined ? !has : Boolean(force);
        if (next) s.add(c); else s.delete(c);
        node.attrs.class = Array.from(s).join(' ');
        return next;
      },
      contains(c) { return this._set().has(c); },
    },
    get id() { return this.attrs.id || ''; },
    set id(v) { this.attrs.id = String(v); },
    get defaultValue() { return String(this.attrs.value ?? ''); },
    get value() { return this._value ?? this.defaultValue; },
    set value(v) { this._value = String(v); },
    get min() { return this.attrs.min || '0'; },
    get max() { return this.attrs.max || '100'; },
    get step() { return this.attrs.step || '1'; },
    get firstChild() { return this.children[0] || null; },
    get childNodes() { return this.children; },
    get textContent() {
      if (this.children.length === 0) return this._text;
      return this._text + this.children.map(c => c.textContent).join('');
    },
    set textContent(v) {
      this._text = String(v);
      this.children = [];
    },
    get innerHTML() { return this._innerHTML || ''; },
    set innerHTML(v) { this._innerHTML = String(v); this._text = ''; this.children = []; },
    getAttribute(k) {
      if (Object.prototype.hasOwnProperty.call(this.attrs, k)) return this.attrs[k];
      const lk = String(k).toLowerCase();
      return Object.prototype.hasOwnProperty.call(this.attrs, lk) ? this.attrs[lk] : null;
    },
    setAttribute(k, v) {
      if (k === 'class') this.attrs.class = String(v);
      this.attrs[k] = String(v);
      const lk = String(k).toLowerCase();
      if (lk !== k && Object.prototype.hasOwnProperty.call(this.attrs, lk)) {
        delete this.attrs[lk];
      }
    },
    removeAttribute(k) { delete this.attrs[k]; },
    cloneNode(deep = false) {
      const copy = makeNode({tag: this._tag, attrs: this.attrs, text: this._text}, null);
      copy.style.cssText = this.style.cssText;
      if (deep) {
        for (const child of this.children) copy.appendChild(child.cloneNode(true));
      }
      return copy;
    },
    replaceWith(child) {
      const parent = this.parentNode;
      if (!parent || child === this) return;
      if (child.parentNode) child.parentNode.removeChild(child);
      const i = parent.children.indexOf(this);
      parent.children[i] = child;
      child.parentNode = child.parentElement = parent;
      this.parentNode = this.parentElement = null;
      // Resets can swap an entire SVG group. Lookups must point to the new descendants.
      let root = parent;
      while (root.parentNode) root = root.parentNode;
      root.reindex?.();
    },
    appendChild(child) {
      child.parentNode = child.parentElement = this;
      this.children.push(child);
      return child;
    },
    removeChild(child) {
      const idx = this.children.indexOf(child);
      if (idx >= 0) this.children.splice(idx, 1);
      child.parentNode = child.parentElement = null;
      return child;
    },
    addEventListener(type, fn) {
      if (!this._listeners[type]) this._listeners[type] = [];
      this._listeners[type].push(fn);
    },
    dispatchEvent(evt) {
      const e = evt || {};
      if (!e.target) e.target = this;
      e.stopPropagation = () => { e._stopped = true; };
      let cur = this;
      while (cur && !e._stopped) {
        const list = (cur._listeners && cur._listeners[e.type]) || [];
        for (const fn of list) fn.call(cur, e);
        cur = cur.parentNode;
      }
    },
    getBoundingClientRect() {
      return { left: 0, top: 0, width: 640, height: 400, right: 640, bottom: 400 };
    },
    closest(sel) {
      let cur = this;
      while (cur) {
        if (matchesSelector(cur, sel)) return cur;
        cur = cur.parentNode;
      }
      return null;
    },
    querySelectorAll(sel) { return findAll(this, sel); },
    querySelector(sel) { return findAll(this, sel)[0] || null; },
  };
  for (const ch of raw.children || []) {
    node.children.push(makeNode(ch, node));
  }
  return node;
}

function matchesSelector(node, sel) {
  if (!node || !node._tag) return false;
  const s = sel.trim();
  const m = s.match(/^([a-zA-Z0-9_-]+)?(?:\.([a-zA-Z0-9_-]+))?(?:\[([a-zA-Z0-9_-]+)=["']?([^"'\]]+)["']?\])?$/);
  if (!m) return false;
  const [, tag, cls, attrK, attrV] = m;
  if (tag && node._tag !== tag.toLowerCase()) return false;
  if (cls && !node.classList.contains(cls)) return false;
  if (attrK && node.getAttribute(attrK) !== attrV) return false;
  return true;
}

function findAll(root, sel) {
  const out = [];
  function walk(n) {
    for (const ch of n.children || []) {
      if (matchesSelector(ch, sel)) out.push(ch);
      walk(ch);
    }
  }
  walk(root);
  return out;
}

function collectById(root) {
  const map = new Map();
  function walk(n) {
    if (n.attrs && n.attrs.id) map.set(n.attrs.id, n);
    for (const ch of n.children || []) walk(ch);
  }
  walk(root);
  return map;
}

function runTemplateCase(item) {
  const tree = makeNode(item.dom, null);
  let byId = collectById(tree);
  tree.reindex = () => { byId = collectById(tree); };
  const postedMessages = [];
  const docListeners = {};
  const winListeners = {};
  const documentObj = {
    documentElement: findAll(tree, 'html')[0] || tree,
    body: findAll(tree, 'body')[0] || tree,
    getElementById(id) { return byId.get(id) || null; },
    querySelector(sel) { return findAll(tree, sel)[0] || null; },
    querySelectorAll(sel) { return findAll(tree, sel); },
    createElementNS(ns, tag) {
      const el = makeNode({ tag, attrs: {}, text: '', children: [] }, null);
      el.namespaceURI = ns;
      return el;
    },
    addEventListener(type, fn) {
      if (!docListeners[type]) docListeners[type] = [];
      docListeners[type].push(fn);
    },
  };
  const windowObj = {
    parent: {
      postMessage(msg, target) { postedMessages.push({ msg, target }); },
    },
    matchMedia() { return { matches: false }; },
    addEventListener(type, fn) {
      if (!winListeners[type]) winListeners[type] = [];
      winListeners[type].push(fn);
    },
  };
  windowObj.window = windowObj;
  const sandbox = {
    document: documentObj,
    window: windowObj,
    Event: class Event {
      constructor(type, init = {}) { this.type = type; this.bubbles = Boolean(init.bubbles); }
      preventDefault() { this.defaultPrevented = true; }
    },
    Math,
    Number,
    String,
    Array,
    Object,
    JSON,
    Boolean,
    parseFloat,
    parseInt,
    isNaN,
    isFinite,
    setTimeout(fn) { try { if (typeof fn === 'function') fn(); } catch (_) {} return 0; },
    clearTimeout() {},
    console,
  };
  vm.createContext(sandbox);
  for (const code of item.scripts || []) {
    const s = new vm.Script(code);
    s.runInContext(sandbox);
  }

  function snapshotState(tag) {
    const svgs = findAll(tree, 'svg');
    const svg = svgs[0] || null;
    const vb = svg ? String(svg.getAttribute('viewBox') || svg.getAttribute('viewbox') || '') : '';
    const texts = findAll(tree, 'text').map(t => ({
      id: t.id,
      x: t.getAttribute('x'),
      y: t.getAttribute('y'),
      text: t.textContent,
    }));
    const kpis = findAll(tree, '.lk-kpi').concat(findAll(tree, '.pill')).map(k => ({
      id: k.id,
      text: k.textContent,
    }));
    const elements = {};
    for (const n of findAll(tree, 'path')
      .concat(findAll(tree, 'polygon'))
      .concat(findAll(tree, 'polyline'))
      .concat(findAll(tree, 'circle'))
      .concat(findAll(tree, 'ellipse'))
      .concat(findAll(tree, 'rect'))
      .concat(findAll(tree, 'line'))
      .concat(findAll(tree, 'text'))
      .concat(findAll(tree, 'tspan'))
      .concat(findAll(tree, 'g'))) {
      if (n.id) {
        const disp = Object.prototype.hasOwnProperty.call(n.style._props, 'display')
          ? n.style._props.display
          : '';
        elements[n.id] = {
          tag: n._tag,
          attrs: Object.assign({}, n.attrs),
          display: disp,
          text: n.textContent,
          childCount: n.children.length,
        };
      }
    }
    const allSvgGeom = [];
    if (svg) {
      function walkSvg(n, ancHidden) {
        const disp = Object.prototype.hasOwnProperty.call(n.style._props, 'display')
          ? String(n.style._props.display)
          : '';
        const selfHidden = Boolean(ancHidden) || disp.trim().toLowerCase() === 'none';
        if (['path', 'polygon', 'polyline', 'circle', 'ellipse', 'rect', 'line'].includes(n._tag)) {
          let clipped = false;
          let p = n;
          while (p && p !== svg) {
            if (p.getAttribute('clip-path')) { clipped = true; break; }
            p = p.parentNode;
          }
          allSvgGeom.push({
            tag: n._tag,
            id: n.id,
            parentId: n.parentNode ? n.parentNode.id : '',
            attrs: Object.assign({}, n.attrs),
            clipped,
            hidden: selfHidden,
          });
        }
        for (const c of n.children || []) walkSvg(c, selfHidden);
      }
      walkSvg(svg, false);
    }
    const byIdText = {};
    for (const [k, v] of byId.entries()) {
      byIdText[k] = v.textContent;
    }
    return { tag, viewBox: vb, texts, kpis, byIdText, elements, allSvgGeom };
  }

  const states = [snapshotState('initial')];
  if (item.exerciseAll !== false) {
    const segs = findAll(tree, '.lk-seg');
    for (const seg of segs) {
      const btns = findAll(seg, 'button');
      for (const btn of btns) {
        btn.dispatchEvent({ type: 'click', target: btn });
        states.push(snapshotState('seg:' + (seg.id || '') + '=' + (btn.getAttribute('data-val') || btn.value)));
      }
    }
    const sliders = findAll(tree, 'input.lk-slider');
    for (const sl of sliders) {
      const mn = parseFloat(sl.min || '0');
      const mx = parseFloat(sl.max || '100');
      const step = parseFloat(sl.step || '1') || 1;
      const mid = mn + Math.round(((mx - mn) / 2) / step) * step;
      for (const [label, v] of [['min', mn], ['mid', mid], ['max', mx]]) {
        sl.value = String(v);
        sl.dispatchEvent({ type: 'input', target: sl });
        sl.dispatchEvent({ type: 'change', target: sl });
        states.push(snapshotState('slider:' + sl.id + '=' + label));
      }
    }
    for (const btn of findAll(tree, 'button')) {
      if (btn.getAttribute('data-go') === 'reset') {
        btn.dispatchEvent({ type: 'click', target: btn });
        states.push(snapshotState('reset'));
      }
    }
  }
  if (item.customActions) {
    for (const act of item.customActions) {
      if (act.type === 'setSeg') {
        const seg = byId.get(act.segId);
        if (seg) {
          for (const b of findAll(seg, 'button')) {
            if ((b.getAttribute('data-val') || b.value) === act.value) {
              b.dispatchEvent({ type: 'click', target: b });
            }
          }
        }
      } else if (act.type === 'setSlider') {
        const sl = byId.get(act.id);
        if (sl) {
          sl.value = String(act.value);
          sl.dispatchEvent({ type: 'input', target: sl });
          sl.dispatchEvent({ type: 'change', target: sl });
        }
      } else if (act.type === 'click') {
        const el = byId.get(act.id);
        if (el) el.dispatchEvent({ type: 'click', target: el });
      } else if (act.type === 'snapshot') {
        states.push(snapshotState(act.tag || 'custom'));
      }
    }
  }
  // Inspect the handlers attached by the executed code, including event
  // delegation. ID prefixes are often composed at run time by the shell.
  const controls = [];
  for (const tag of ['input', 'button', 'select']) {
    for (const node of findAll(tree, tag)) {
      const handlers = new Set();
      for (let n = node; n; n = n.parentNode) {
        for (const type of Object.keys(n._listeners || {})) {
          if (n._listeners[type].length) handlers.add(type);
        }
      }
      controls.push({id: node.id, tag, handlers: [...handlers]});
    }
  }
  return { states, postedMessages, controls };
}

const payload = JSON.parse(fs.readFileSync(0, 'utf8'));
const results = payload.map(item => {
  try {
    return { id: item.id, ok: true, ...runTemplateCase(item) };
  } catch (err) {
    return { id: item.id, ok: false, error: String(err && err.stack ? err.stack : err) };
  }
});
process.stdout.write(JSON.stringify(results));
"""


def _run_node_templates(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node executable not available for V8 template checks")
    proc = subprocess.run(
        [node_bin, "-e", _NODE_HARNESS_JS],
        input=json.dumps(cases),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert proc.returncode == 0, f"Node harness failed: {proc.stderr}"
    return json.loads(proc.stdout)


def _exec_single_template(
    tid: str,
    params: dict[str, Any] | None = None,
    custom_actions: list[dict[str, Any]] | None = None,
    *,
    exercise_all: bool = False,
) -> dict[str, Any]:
    html = render_visualizer_template(tid, params or {})
    dom, tpl_scripts, _ = _parse_html_for_node(html)
    res = _run_node_templates(
        [
            {
                "id": tid,
                "dom": dom,
                "scripts": tpl_scripts,
                "exerciseAll": exercise_all,
                "customActions": custom_actions or [],
            }
        ]
    )[0]
    assert res["ok"], f"{tid} JS runtime failure: {res.get('error')}"
    return res


# ── 1. Kit v2 79 Catalog, Hygiene, Bare '^', Node V8 Execution & Bounds ──────


def _assert_no_raw_exponents(html: str) -> None:
    # The shared SVG tokenizer uses two anchored regex literals. Check
    # everything else including scripts and dynamically produced readouts.
    checked = html.replace(r"/^(\d*)/", "").replace(r"/^[A-Za-z]\d/", "")
    assert "^" not in checked


def test_kit_v2_79_catalog_order_and_strict_hygiene() -> None:
    assert len(KIT_V2_TEMPLATE_IDS) == 106
    assert len(TEMPLATE_BUILDERS) == 106
    assert U_PROB_G2_TEMPLATE_IDS == EXPECTED_U_PROB_3_IDS
    assert (
        KIT_V2_TEMPLATE_IDS[:82]
        == EXPECTED_FIRST_64_IDS + EXPECTED_EXTRA_15_IDS + U_PROB_G2_TEMPLATE_IDS
    )
    assert KIT_V2_TEMPLATE_IDS[82:94] == G6_12_TEMPLATE_IDS
    assert KIT_V2_TEMPLATE_IDS[94:100] == WAVE_B_6_TEMPLATE_IDS

    bad_non_finite = re.compile(r"\b(?:NaN|Infinity)\b")
    for tid in KIT_V2_TEMPLATE_IDS:
        html = render_visualizer_template(tid)
        assert "$" not in html, f"{tid} contains '$'"
        assert not re.search(r"https?://", html, re.IGNORECASE), f"{tid} contains external URL"
        assert "feTurbulence" not in html, f"{tid} contains feTurbulence"
        assert not re.search(r"\beval\s*\(|\bnew\s+Function\b", html), (
            f"{tid} contains eval/Function"
        )
        # G-16: Zero bare ASCII '^' anywhere in rendered HTML/SVG/JS readouts
        _assert_no_raw_exponents(html)
        assert not bad_non_finite.search(html), f"{tid} contains NaN/Infinity literal"


def test_all_79_templates_execute_in_node_v8_zero_nan_zero_unclipped_overflow() -> None:
    cases: list[dict[str, Any]] = []
    for tid in KIT_V2_TEMPLATE_IDS:
        html = render_visualizer_template(tid)
        dom, tpl_scripts, _ = _parse_html_for_node(html)
        cases.append({"id": tid, "dom": dom, "scripts": tpl_scripts, "exerciseAll": True})

    results = _run_node_templates(cases)
    assert len(results) == 106

    bad_tok = re.compile(r"\b(?:NaN|Infinity|undefined)\b")
    for res in results:
        tid = res["id"]
        assert res["ok"], f"{tid} threw in V8: {res.get('error')}"
        for st in res["states"]:
            tag = st["tag"]
            vb_parts = [float(p) for p in re.split(r"[\s,]+", st["viewBox"].strip()) if p]
            assert len(vb_parts) == 4, f"{tid} ({tag}) invalid viewBox: {st['viewBox']!r}"
            vx, vy, vw, vh = vb_parts
            # Allow small stroke/padding tolerance on viewBox bounds when unclipped
            pad = 24.0
            for kpi in st["kpis"]:
                assert not bad_tok.search(kpi["text"]), f"{tid} ({tag}) KPI NaN/undef: {kpi}"
                assert "^" not in kpi["text"], f"{tid} ({tag}) KPI bare '^': {kpi}"
            for txt in st["texts"]:
                assert not bad_tok.search(txt["text"]), f"{tid} ({tag}) SVG text NaN/undef: {txt}"
                assert "^" not in txt["text"], f"{tid} ({tag}) SVG text bare '^': {txt}"

            for g in st["allSvgGeom"]:
                if g["hidden"] or g["clipped"]:
                    continue
                attrs = g["attrs"]
                for ak, av in attrs.items():
                    if ak in (
                        "x",
                        "y",
                        "x1",
                        "y1",
                        "x2",
                        "y2",
                        "cx",
                        "cy",
                        "r",
                        "rx",
                        "ry",
                        "width",
                        "height",
                        "d",
                        "points",
                    ):
                        assert "NaN" not in av and "Infinity" not in av, (
                            f"{tid} ({tag}) {g['tag']}#{g['id']} {ak}={av!r}"
                        )
                if g["tag"] == "rect":
                    for dim_k in ("width", "height"):
                        if dim_k in attrs:
                            assert float(attrs[dim_k]) >= 0.0, (
                                f"{tid} ({tag}) rect#{g['id']} negative {dim_k}={attrs[dim_k]}"
                            )
                    if "y" in attrs and "height" in attrs:
                        ry = float(attrs["y"])
                        rh = float(attrs["height"])
                        assert ry >= vy - pad and ry + rh <= vy + vh + pad, (
                            f"{tid} ({tag}) unclipped rect#{g['id']} y={ry}..{ry + rh} outside [{vy}, {vy + vh}]"
                        )
                elif g["tag"] == "circle":
                    if "r" in attrs:
                        assert float(attrs["r"]) >= 0.0, (
                            f"{tid} ({tag}) circle#{g['id']} negative r"
                        )
                elif g["tag"] in ("path", "polygon", "polyline"):
                    pts_str = attrs.get("points") or attrs.get("d") or ""
                    nums = [float(x) for x in re.findall(r"[-+]?\d+(?:\.\d+)?", pts_str)]
                    # Check y-coordinates where pairs are clear (polygon/polyline)
                    if g["tag"] in ("polygon", "polyline") and len(nums) >= 2:
                        xs = nums[0::2]
                        ys = nums[1::2]
                        assert all(vx - pad <= x <= vx + vw + pad for x in xs), (
                            f"{tid} ({tag}) {g['tag']}#{g['id']} x out of bounds: {xs}"
                        )
                        assert all(vy - pad <= y <= vy + vh + pad for y in ys), (
                            f"{tid} ({tag}) {g['tag']}#{g['id']} y out of bounds: {ys}"
                        )


# ── 2. G-12 Shared CSS & Bridge JS Nonce Forwarding ───────────────────────────


def test_g12_shared_css_overflow_auto_and_bridge_js_nonce_forwarding() -> None:
    assert "overflow-y:hidden" not in _SHARED_CSS
    assert "overflow-y:auto" in _SHARED_CSS
    assert "overflow-x:hidden" in _SHARED_CSS

    assert "lucern-kit-nonce" in _BRIDGE_JS
    assert "nonce:" in _BRIDGE_JS or "'nonce':" in _BRIDGE_JS
    assert "$" not in _BRIDGE_JS

    # Execute _BRIDGE_JS in Node V8 with injected <meta name="lucern-kit-nonce">
    html = render_visualizer_template("math_geom_svg_v1")
    injected = html.replace(
        "<head>",
        '<head><meta name="lucern-kit-nonce" content="0123456789abcdef0123456789abcdef">',
        1,
    )
    dom, _, bridge_scripts = _parse_html_for_node(injected)
    assert bridge_scripts
    res = _run_node_templates(
        [{"id": "bridge", "dom": dom, "scripts": bridge_scripts, "exerciseAll": False}]
    )[0]
    assert res["ok"], res.get("error")
    assert any(
        p["msg"].get("type") == "lucern-kit-height"
        and p["msg"].get("nonce") == "0123456789abcdef0123456789abcdef"
        for p in res["postedMessages"]
    ), f"Bridge failed to forward nonce: {res['postedMessages']}"


# ── 3. G-19 ClipPaths ─────────────────────────────────────────────────────────


def test_g19_clip_paths_present_on_overflow_prone_templates() -> None:
    clip_templates = (
        "math_func_linear_quad_inv_v1",
        "hmath_conic_ecc_v1",
        "hmath_normal_hist_v1",
        "phys_projectile_circle_v1",
        "phys_mag_boundary_circle_v1",
        "linalg_transform_det_v1",
        "ucalc_deriv_tangent_mvt_v1",
        "ucalc_antideriv_ftc_area_v1",
        "ucalc_ode_slope_field_v1",
        "ucalc_space_surface_quadric_v1",
    )
    for tid in clip_templates:
        html = render_visualizer_template(tid)
        assert "<clipPath" in html, f"{tid} missing <clipPath>"
        assert 'clip-path="url(#' in html, f"{tid} missing clip-path='url(#...)' usage"


# ── 4. G-02, G-03, G-20, G-21, G-24 Functional Fixes ─────────────────────────


def test_g02_hmath_space_vec_3d_face_normal_hidden_edge_visibility() -> None:
    res = _exec_single_template(
        "hmath_space_vec_3d_v1",
        custom_actions=[
            {"type": "setSlider", "id": "sv-yaw", "value": 35},
            {"type": "setSlider", "id": "sv-pit", "value": 25},
            {"type": "snapshot", "tag": "yaw35_pit25"},
            {"type": "setSlider", "id": "sv-yaw", "value": 75},
            {"type": "setSlider", "id": "sv-pit", "value": 55},
            {"type": "snapshot", "tag": "yaw75_pit55"},
        ],
    )
    st = res["states"][1]
    back_d = st["elements"]["sv-box-back"]["attrs"]["d"]
    front_d = st["elements"]["sv-box"]["attrs"]["d"]
    assert back_d.strip(), "Hidden-edge path sv-box-back should not be empty"
    assert front_d.strip(), "Visible-edge path sv-box should not be empty"

    # Compute projected c01=(-1,1,0), t01=(-1,1,1.35) and c00=(-1,-1,0), t00=(-1,-1,1.35)
    # At yaw=35, pitch=25 (view from +x,-y,+z side or camera direction), c01-t01 is the back-most vertical edge
    # shared by x=-1 and y=+1 faces; c00-t00 belongs to visible front face y=-1.
    import math

    cy, syv = math.cos(math.radians(35)), math.sin(math.radians(35))
    cp, spv = math.cos(math.radians(25)), math.sin(math.radians(25))

    def proj(x: float, y: float, z: float) -> tuple[float, float]:
        rx = x * cy - y * syv
        ry = x * syv + y * cy
        return (295 + rx * 105, 258 - (z * cp - ry * spv) * 105)

    def seg(p1: tuple[float, float], p2: tuple[float, float]) -> str:
        return f"M{p1[0]:.1f} {p1[1]:.1f} L{p2[0]:.1f} {p2[1]:.1f}"

    def _extract_edges(d_str: str) -> set[tuple[str, str]]:
        edges: set[tuple[str, str]] = set()
        for m in re.finditer(
            r"M\s*([-+]?\d+(?:\.\d+)?\s+[-+]?\d+(?:\.\d+)?)\s*L\s*([-+]?\d+(?:\.\d+)?\s+[-+]?\d+(?:\.\d+)?)",
            d_str,
        ):
            p1, p2 = m.group(1), m.group(2)
            edges.add(tuple(sorted((p1, p2))))  # type: ignore[arg-type]
        return edges

    c01, t01 = proj(-1, 1, 0), proj(-1, 1, 1.35)
    c00, t00 = proj(-1, -1, 0), proj(-1, -1, 1.35)
    e_c01_t01 = tuple(sorted((f"{c01[0]:.1f} {c01[1]:.1f}", f"{t01[0]:.1f} {t01[1]:.1f}")))
    e_c00_t00 = tuple(sorted((f"{c00[0]:.1f} {c00[1]:.1f}", f"{t00[0]:.1f} {t00[1]:.1f}")))

    back_edges = _extract_edges(back_d)
    front_edges = _extract_edges(front_d)
    assert not (back_edges & front_edges), (
        f"Edge overlap between solid and dashed: {back_edges & front_edges}"
    )
    assert len(back_edges | front_edges) == 12, (
        f"Expected 12 cuboid edges, got {len(back_edges | front_edges)}"
    )
    # G-02 fix: c01-t01 is on a visible face (solid), while c00-t00 is hidden (dashed)
    assert e_c01_t01 in front_edges, f"c01-t01 must be solid in sv-box; front={front_edges}"
    assert e_c00_t00 in back_edges, f"c00-t00 must be dashed in sv-box-back; back={back_edges}"


def test_g03_math_geom_svg_pythagoras_outer_square_and_bounds() -> None:
    actions = [{"type": "setSeg", "segId": "geom-mode", "value": "pythagoras"}]
    for ang in (25, 35, 45, 55, 65):
        actions.append({"type": "setSlider", "id": "geom-ang", "value": ang})
        actions.append({"type": "snapshot", "tag": f"pyth_{ang}"})
    res = _exec_single_template(
        "math_geom_svg_v1", params={"mode": "pythagoras"}, custom_actions=actions
    )

    for st in res["states"][1:]:
        pyth_grp = st["elements"]["geom-pyth-grp"]
        assert pyth_grp["display"] != "none"
        sq_a_pts = st["elements"]["geom-sq-a"]["attrs"].get("points", "")
        sq_b_pts = st["elements"]["geom-sq-b"]["attrs"].get("points", "")
        assert len(sq_a_pts.split()) == 4
        assert len(sq_b_pts.split()) == 4
        # Outer hypotenuse square c² must also exist inside geom-pyth-grp
        polys_in_pyth = [
            g
            for g in st["allSvgGeom"]
            if g["tag"] == "polygon"
            and g["id"] not in ("geom-tri", "geom-tri2")
            and not g["hidden"]
        ]
        assert len(polys_in_pyth) >= 3, (
            f"Pythagoras mode at {st['tag']} must draw all 3 squares (a², b², c²), got {len(polys_in_pyth)}"
        )
        for poly in polys_in_pyth:
            nums = [float(v) for v in re.findall(r"[-+]?\d+(?:\.\d+)?", poly["attrs"]["points"])]
            xs, ys = nums[0::2], nums[1::2]
            assert all(0.0 <= x <= 640.0 for x in xs), f"x out of 640: {xs}"
            assert all(0.0 <= y <= 400.0 for y in ys), f"y out of 400: {ys}"


def test_g20_g21_g24_science_and_math_template_fixes() -> None:
    # 1. math_angle_parallel_v1: a2 label shows corresponding angle "同位" (not "补")
    ap_res = _exec_single_template(
        "math_angle_parallel_v1",
        custom_actions=[
            {"type": "setSeg", "segId": "ap-mode", "value": "fz_u"},
            {"type": "setSlider", "id": "ap-ang", "value": 60},
            {"type": "snapshot", "tag": "fz_u_60"},
        ],
    )
    a2_txt = ap_res["states"][1]["elements"]["ap-a2-txt"]["text"]
    assert "同位" in a2_txt and "补" not in a2_txt, f"Unexpected a2 label: {a2_txt!r}"

    # 2. phys_mag_boundary_circle_v1: circle boundary entry satisfies v · r̂ == 0 across alpha
    mb_res = _exec_single_template(
        "phys_mag_boundary_circle_v1",
        params={"bound": "circle", "alpha": 30, "v_scale": 70},
        custom_actions=[
            {"type": "setSeg", "segId": "mb-bnd", "value": "circle"},
            {"type": "setSlider", "id": "mb-a", "value": 30},
            {"type": "snapshot", "tag": "circle_30"},
        ],
    )
    st_mb = mb_res["states"][1]
    vv = st_mb["elements"]["mb-vvec"]["attrs"]
    rd = st_mb["elements"]["mb-rad"]["attrs"]
    vx1, vy1, vx2, vy2 = float(vv["x1"]), float(vv["y1"]), float(vv["x2"]), float(vv["y2"])
    rx1, ry1, rx2, ry2 = float(rd["x1"]), float(rd["y1"]), float(rd["x2"]), float(rd["y2"])
    vdx, vdy = vx2 - vx1, vy2 - vy1
    rdx, rdy = rx2 - rx1, ry2 - ry1
    dot = abs(vdx * rdx + vdy * rdy)
    assert dot < 1.0, f"Circle magnetic boundary v · r != 0 (dot={dot})"

    # 3. hmath_conic_ecc_v1: hyperbola asymptotes pass through true center (NOT focus 286,200)
    ce_res = _exec_single_template(
        "hmath_conic_ecc_v1",
        params={"e": 1.6},
        custom_actions=[
            {"type": "setSlider", "id": "ce-e", "value": 160},
            {"type": "snapshot", "tag": "hyper_160"},
        ],
    )
    a1 = ce_res["states"][1]["elements"]["ce-asym1"]["attrs"]
    a2 = ce_res["states"][1]["elements"]["ce-asym2"]["attrs"]
    x1_1, y1_1, x2_1, y2_1 = float(a1["x1"]), float(a1["y1"]), float(a1["x2"]), float(a1["y2"])
    x1_2, y1_2, x2_2, y2_2 = float(a2["x1"]), float(a2["y1"]), float(a2["x2"]), float(a2["y2"])
    # Intersection of the two asymptotes is the true center (on y=200)
    # y_1 at x=286 should NOT equal 200 (would mean passing through focus!)
    slope1 = (y2_1 - y1_1) / (x2_1 - x1_1)
    y_at_focus = y1_1 + slope1 * (286.0 - x1_1)
    assert abs(y_at_focus - 200.0) > 10.0, (
        f"Hyperbola asymptote still passes through focus (286, 200): y(286)={y_at_focus}"
    )

    # 4. hmath_normal_hist_v1: active mu slider + normalized PDF without vertical overflow
    nh_html = render_visualizer_template("hmath_normal_hist_v1", {"mode": "normal"})
    assert 'id="nh-mu"' in nh_html or "mu" in nh_html.lower()
    nh_res = _exec_single_template(
        "hmath_normal_hist_v1",
        params={"mode": "normal"},
        custom_actions=[
            {"type": "setSeg", "segId": "nh-mode", "value": "normal"},
            {"type": "setSlider", "id": "nh-sig", "value": 5},
            {"type": "snapshot", "tag": "sig_05"},
            {"type": "setSlider", "id": "nh-sig", "value": 20},
            {"type": "snapshot", "tag": "sig_20"},
        ],
    )
    bell_05_d = nh_res["states"][1]["elements"]["nh-bell"]["attrs"]["d"]
    bell_20_d = nh_res["states"][2]["elements"]["nh-bell"]["attrs"]["d"]
    assert bell_05_d != bell_20_d
    ys_05 = [
        float(m.group(2))
        for m in re.finditer(r"[ML]\s*([-+]?\d+(?:\.\d+)?)\s+([-+]?\d+(?:\.\d+)?)", bell_05_d)
    ]
    assert ys_05 and min(ys_05) >= 0.0, f"Normal bell overflows top of viewBox: min_y={min(ys_05)}"

    # 5. chem_organic_func_isomer_v1: 2:2:1 benzene NMR (never 3/6/10)
    co_res = _exec_single_template(
        "chem_organic_func_isomer_v1",
        params={"mode": "isomer_nmr"},
        custom_actions=[
            {"type": "setSeg", "segId": "or-mode", "value": "isomer_nmr"},
            {"type": "snapshot", "tag": "isomer_nmr"},
        ],
    )
    all_txt = (
        " ".join(t["text"] for t in co_res["states"][1]["texts"])
        + " "
        + " ".join(k["text"] for k in co_res["states"][1]["kpis"])
    )
    assert "2:2:1" in all_txt or "2 : 2 : 1" in all_txt, (
        f"Missing 2:2:1 benzene NMR ratio: {all_txt}"
    )
    assert "3/6/10" not in all_txt

    # 6. ucalc_deriv_tangent_mvt_v1: genuine Cauchy mode & Rolle inside bounds
    udm_res = _exec_single_template(
        "ucalc_deriv_tangent_mvt_v1",
        custom_actions=[
            {"type": "setSeg", "segId": "udm-mode", "value": "cauchy"},
            {"type": "snapshot", "tag": "cauchy"},
            {"type": "setSeg", "segId": "udm-mode", "value": "rolle"},
            {"type": "setSlider", "id": "udm-a", "value": -32},
            {"type": "setSlider", "id": "udm-b", "value": 48},
            {"type": "snapshot", "tag": "rolle_wide"},
        ],
    )
    cauchy_curve = udm_res["states"][1]["elements"]["udm-curve"]["attrs"]["d"]
    rolle_curve = udm_res["states"][2]["elements"]["udm-curve"]["attrs"]["d"]
    assert cauchy_curve != rolle_curve
    # Rolle curve y-coordinates should not massively overflow bottom 400
    rolle_ys = [
        float(m.group(2))
        for m in re.finditer(r"[ML]([-+]?\d+(?:\.\d+)?)\s+([-+]?\d+(?:\.\d+)?)", rolle_curve)
    ]
    assert rolle_ys and max(rolle_ys) <= 420.0, (
        f"Rolle curve overflows bottom: max_y={max(rolle_ys)}"
    )

    # 7. ucalc_antideriv_ftc_area_v1: subst mode conserves integral area
    uft_res = _exec_single_template(
        "ucalc_antideriv_ftc_area_v1",
        custom_actions=[
            {"type": "setSeg", "segId": "uft-mode", "value": "ftc"},
            {"type": "snapshot", "tag": "ftc"},
            {"type": "setSeg", "segId": "uft-mode", "value": "subst"},
            {"type": "snapshot", "tag": "subst"},
        ],
    )
    ftc_k1 = uft_res["states"][1]["kpis"][0]["text"]
    subst_k1 = uft_res["states"][2]["kpis"][0]["text"]
    ftc_val = re.search(r"([-+]?\d+\.\d+)", ftc_k1)
    subst_val = re.search(r"([-+]?\d+\.\d+)", subst_k1)
    assert ftc_val and subst_val
    assert abs(float(ftc_val.group(1)) - float(subst_val.group(1))) < 0.05, (
        f"Substitution inflated area: ftc={ftc_k1!r} vs subst={subst_k1!r}"
    )

    # 8. phys_j_motion_st_vt_graph_v1: braking clamps v=0 and keeps s monotonic at s_max
    pjm_res = _exec_single_template(
        "phys_j_motion_st_vt_graph_v1",
        custom_actions=[
            {"type": "setSeg", "segId": "pjm-mode", "value": "accel"},
            {"type": "setSlider", "id": "pjm-v0", "value": 10},  # 1.0 m/s
            {"type": "setSlider", "id": "pjm-dv", "value": -15},  # -1.5 m/s²
            {"type": "setSlider", "id": "pjm-t", "value": 20},  # 2.0 s
            {"type": "snapshot", "tag": "brake_t2"},
            {"type": "setSlider", "id": "pjm-t", "value": 50},  # 5.0 s
            {"type": "snapshot", "tag": "brake_t5"},
        ],
    )
    s_t2 = float(re.search(r"([-+]?\d+\.\d+)", pjm_res["states"][1]["kpis"][0]["text"]).group(1))
    s_t5 = float(re.search(r"([-+]?\d+\.\d+)", pjm_res["states"][2]["kpis"][0]["text"]).group(1))
    v_t5 = float(re.search(r"([-+]?\d+\.\d+)", pjm_res["states"][2]["kpis"][1]["text"]).group(1))
    assert v_t5 == 0.0, f"Braking vehicle should stop at v=0, got {v_t5}"
    assert s_t5 >= s_t2 and s_t5 > 0.0, f"Braking displacement reversed: s(2s)={s_t2}, s(5s)={s_t5}"

    # 9. ucalc_ode_slope_field_v1: damped phase plane uses dv/dy matching trajectory
    uos_res = _exec_single_template(
        "ucalc_ode_slope_field_v1",
        custom_actions=[
            {"type": "setSeg", "segId": "uos-mode", "value": "damped"},
            {"type": "setSlider", "id": "uos-y0", "value": 20},
            {"type": "snapshot", "tag": "damped"},
        ],
    )
    assert uos_res["states"][1]["elements"]["uos-sol"]["attrs"]["d"].startswith("M")

    # 10. ucalc_space_surface_quadric_v1: static z-axis / origin aligned with pr(0,0,0) & hyper2 lower sheet
    usq_res = _exec_single_template(
        "ucalc_space_surface_quadric_v1",
        custom_actions=[
            {"type": "setSeg", "segId": "usq-surf", "value": "hyper2"},
            {"type": "snapshot", "tag": "hyper2"},
        ],
    )
    st_usq = usq_res["states"][1]
    ax_x_y1 = float(st_usq["elements"]["usq-ax-x"]["attrs"]["y1"])
    ax_y_y1 = float(st_usq["elements"]["usq-ax-y"]["attrs"]["y1"])
    assert ax_x_y1 == 235.0 and ax_y_y1 == 235.0, (
        f"Quadric axes origin ({ax_x_y1}, {ax_y_y1}) not aligned with pr(0,0,0) sy=235"
    )
    assert st_usq["elements"]["usq-wire"]["childCount"] >= 8


# ── 5. G-11 PEP 562 Lazy Atlas Import ─────────────────────────────────────────


def test_g11_atlas_lazy_import_speed_and_all_symbols() -> None:
    code = (
        "import sys, time\n"
        "t0 = time.perf_counter()\n"
        "import deeptutor.learning.atlas as atlas\n"
        "ms = (time.perf_counter() - t0) * 1000.0\n"
        "assert 'deeptutor.agents.visualize' not in sys.modules, 'Eagerly pulled visualize'\n"
        "assert 'deeptutor.learning.atlas.html_templates' not in sys.modules, 'Eagerly pulled html_templates'\n"
        "assert len(atlas.__all__) == 28, len(atlas.__all__)\n"
        "assert set(atlas.__all__) == set(atlas._EXPORT_MAP)\n"
        "for sym in atlas.__all__:\n"
        "    assert getattr(atlas, sym) is not None\n"
        "print(f'ATLAS_IMPORT_MS={ms:.1f}')\n"
    )
    env = dict(os.environ)
    env["PYTHONPATH"] = str(_DT_SRC)
    proc = subprocess.run(
        [sys.executable, "-B", "-c", code],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"Lazy atlas check failed:\n{proc.stderr}\n{proc.stdout}"
    m = re.search(r"ATLAS_IMPORT_MS=([0-9.]+)", proc.stdout)
    assert m, proc.stdout
    elapsed_ms = float(m.group(1))
    # Baseline pre-G11 was 1358.3 ms; G11 requires >= 400 ms drop (< 950 ms)
    assert elapsed_ms < 950.0, (
        f"atlas cold import too slow: {elapsed_ms:.1f} ms (expected < 950 ms, >= 400 ms drop vs 1358 ms)"
    )


# ── 6. G-04 Fail-Closed seed_keys & Strict L1 Validation ──────────────────────


def test_g04_instantiate_fail_closed_and_strict_l1_validation() -> None:
    # Fail-closed ValueError when param_keys lack values (no fake seed_keys={'p':'p'})
    rec = {
        "svg_template": (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 120">'
            '<rect x="10" y="10" width="80" height="40"/>'
            '<circle cx="120" cy="60" r="20"/><line x1="10" y1="90" x2="190" y2="90"/>'
            '<polygon points="10,10 50,10 30,40"/>'
            '<text x="20" y="30">{missing_param}</text></svg>'
        ),
        "param_keys": ["missing_param"],
    }
    with pytest.raises(ValueError, match="Unresolved"):
        store.instantiate_diagram_v2_svg(rec)

    base_ok = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 360 220">'
        '<rect x="20" y="20" width="80" height="40"/>'
        '<circle cx="180" cy="110" r="30"/>'
        '<line x1="20" y1="180" x2="320" y2="180"/>'
        '<polygon points="40,160 120,160 80,100"/>'
        '<text x="180" y="150" dy="1ex">Valid Label</text></svg>'
    )
    assert store.validate_diagram_v2_visual_quality(base_ok)[0] is True

    # Reject NaN, negative width/height/r, malformed path/points, {..} and raw LaTeX in <text>
    bad_cases = [
        base_ok.replace('width="80"', 'width="-10"'),
        base_ok.replace('height="40"', 'height="-5"'),
        base_ok.replace('r="30"', 'r="-12"'),
        base_ok.replace('cx="180"', 'cx="NaN"'),
        base_ok.replace('points="40,160 120,160 80,100"', 'points="40,160 bad"'),
        base_ok.replace("Valid Label", r"\sin(x) + \frac{1}{2}"),
        base_ok.replace("Valid Label", r"\cos\theta \, dx"),
        base_ok.replace("Valid Label", "{unfilled}"),
        base_ok.replace("</svg>", '<path d="M10 10 Labc"/></svg>'),
    ]
    for bad_svg in bad_cases:
        ok, reasons = store.validate_diagram_v2_visual_quality(bad_svg)
        assert not ok, f"Expected strict L1 rejection for: {bad_svg}"
        assert reasons


# ── 7. G-07 Multi-Row get_diagram_v2 Recovery ─────────────────────────────────


def test_g07_get_diagram_v2_multi_row_candidate_loop_recovers_kcs(tmp_path: Path) -> None:
    store.clear_caches()
    # _load_diagrams_v2_subject indexes list[dict] per KC
    u_calc_map = store._load_diagrams_v2_subject("u_calc")
    assert isinstance(u_calc_map.get("u_calc.u11.t07.s1"), list)
    assert len(u_calc_map["u_calc.u11.t07.s1"]) >= 2

    for kc_id in ("h_bio.u02.t02.s1", "h_math.u05.t01.s1", "u_calc.u11.t07.s1"):
        rec = store.get_diagram_v2(kc_id, require_visual_quality=True)
        assert rec is not None, f"Multi-row candidate loop failed to recover {kc_id}"
        assert store.validate_diagram_v2_visual_quality(rec["rendered_svg"])[0] is True

    # Real pack: all multi-row KCs across all 10 subjects return valid SVGs
    subjects = (
        "h_bio",
        "h_chem",
        "h_math",
        "h_phys",
        "j_chem",
        "j_math",
        "j_phys",
        "u_calc",
        "u_linalg",
        "u_prob",
    )
    for sid in subjects:
        kc_rows_map = store._load_diagrams_v2_subject(sid)
        for kc_id in kc_rows_map:
            rec = store.get_diagram_v2(kc_id, require_visual_quality=True)
            assert rec is not None, f"{kc_id} failed strict L1 check"
            assert store.validate_diagram_v2_visual_quality(rec["rendered_svg"])[0] is True

    # Synthetic multi-row recovery: first row broken, second row valid
    syn_dir = tmp_path / "syn_g07" / "diagrams_v2"
    syn_dir.mkdir(parents=True)
    valid_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 140">'
        '<rect x="10" y="10" width="80" height="40"/>'
        '<circle cx="150" cy="70" r="24"/>'
        '<line x1="20" y1="115" x2="210" y2="115"/>'
        '<polygon points="40,95 90,95 65,60"/></svg>'
    )
    syn_rows = [
        {
            "target_id": "syn_broken",
            "sub_kc_id": "h_math.u01.t01.s1",
            "diagram_svg": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><rect width="-10" height="20"/></svg>',
        },
        {
            "target_id": "syn_valid",
            "sub_kc_id": "h_math.u01.t01.s1",
            "diagram_svg": valid_svg,
        },
    ]
    (syn_dir / "h_math.jsonl.gz").write_bytes(
        gzip.compress("".join(json.dumps(r) + "\n" for r in syn_rows).encode("utf-8"), mtime=0)
    )
    store.register_pack_root(tmp_path / "syn_g07", prepend=True)
    try:
        recovered = store.get_diagram_v2("h_math.u01.t01.s1", require_visual_quality=True)
        assert recovered is not None
        assert recovered["target_id"] == "syn_valid"
    finally:
        store.clear_registered_pack_roots()


# ── 8. G-08 International Whiteboard Deck SVG Validation ──────────────────────


def test_g08_international_whiteboard_deck_filters_invalid_and_negative_svgs(
    tmp_path: Path,
) -> None:
    # Uncalibrated built-in AP/MIT courses are retired
    assert store.list_international_courses() == []
    for kc_id in (
        "intl_mit_linalg.u02.k06",
        "intl_mit_prob.u03.k01",
        "intl_ap_calc_bc.u08.k06",
        "intl_ap_calc_bc.u09.k01",
        "intl_ap_calc_bc.u03.k08",
        "intl_ap_phys_c.u05.k02",
    ):
        assert compile_international_whiteboard_deck(kc_id) is None

    # Synthetic negative-height SVG must still be filtered out by G-08 guard
    syn_intl = tmp_path / "syn_g08" / "international_bilingual"
    syn_intl.mkdir(parents=True)
    bad_intl_rows = [
        {
            "kc_id": "intl_mit_prob.u03.k01",
            "course_id": "intl_mit_prob",
            "unit_id": "intl_mit_prob.u03",
            "kc_en": "PMF normalization",
            "diagram_svg": (
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 120">'
                '<rect x="10" y="10" width="30" height="-72"/>'
                '<circle cx="100" cy="60" r="20"/><line x1="10" y1="90" x2="180" y2="90"/>'
                '<polygon points="20,100 60,100 40,70"/></svg>'
            ),
        },
        {
            "kc_id": "intl_mit_prob.u03.k01",
            "course_id": "intl_mit_prob",
            "unit_id": "intl_mit_prob.u03",
            "kc_en": "PMF normalization",
            "frames": [{"frame_index": 1, "keypoint_en": "PMF", "board_markdown_en": "PMF"}],
        },
    ]
    (syn_intl / "intl_mit_prob.jsonl.gz").write_bytes(
        gzip.compress("".join(json.dumps(r) + "\n" for r in bad_intl_rows).encode("utf-8"), mtime=0)
    )
    store.register_pack_root(tmp_path / "syn_g08", prepend=True)
    try:
        bad_deck = compile_international_whiteboard_deck("intl_mit_prob.u03.k01")
        assert bad_deck is not None
        assert [b for f in bad_deck.frames for b in f.blocks if b.kind == "diagram_svg"] == []
    finally:
        store.clear_registered_pack_roots()


# ── 9. G-22 StepScaffoldRuntime & G-16 √(x^2) Source Cleanup ──────────────────


def test_g22_step_scaffold_runtime_rejects_invalid_spec_diagram_svg(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime = StepScaffoldRuntime()
    spec = runtime.registry.get_sub_kc_bank_spec("h_math.u01.t01.s1", seed=0)
    assert spec is not None
    bad_svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 120"><rect x="10" y="10" width="-50" height="40"/><text x="20" y="30">{bad}</text></svg>'
    bad_spec = spec.model_copy(update={"diagram_svg": bad_svg})
    monkeypatch.setattr(runtime.registry, "get_sub_kc_bank_spec", lambda *a, **kw: bad_spec)
    monkeypatch.setattr(store, "get_diagram_v2", lambda *a, **kw: None)

    sess = runtime.start_session(atlas_kc_id="h_math.u01.t01.s1", mode="L1", seed=0)
    assert sess["diagram_svg"] == ""


def test_g16_sqrt_x2_katex_in_bridge_resolver_and_hmath_u03() -> None:
    from deeptutor.learning.atlas.bridge_resolver import CROSS_SUBJECT_BRIDGE_SPECS

    bridge_path = _DT_SRC / "deeptutor" / "learning" / "atlas" / "bridge_resolver.py"
    u03_path = (
        _DT_SRC / "deeptutor" / "learning" / "atlas" / "subjects" / "h_math" / "units" / "u03.json"
    )

    bridge_src = bridge_path.read_text(encoding="utf-8")
    u03_src = u03_path.read_text(encoding="utf-8")
    assert "√(x^2)" not in bridge_src
    assert any(r"$\sqrt{x^2}=|x|$" in s.concept_zh for s in CROSS_SUBJECT_BRIDGE_SPECS)
    assert "√(x^2)" not in u03_src
    assert r"$\\sqrt{x^2}=|x|$" in u03_src
    u03_data = json.loads(u03_src)
    assert any(
        r"$\sqrt{x^2}=|x|$" in v
        for item in u03_data.get("sub_kcs", [])
        for v in item.values()
        if isinstance(v, str)
    ) or r"$\sqrt{x^2}=|x|$" in json.dumps(u03_data, ensure_ascii=False).replace("\\\\", "\\")


# ── 10. Gate 2 Reviewer/Challenger Regression Tests ───────────────────────────


def test_gate2_four_template_math_and_clip_regressions() -> None:
    import math

    # 1. phys_mag_boundary_circle_v1 (single mode, alpha=30):
    #    v · r̂ == 0 at entry AND central angle / θ label / #mb-traj arc equals 2*(90-α) = 120° (no 'θ = 2α' contradiction)
    mb_single = _exec_single_template(
        "phys_mag_boundary_circle_v1",
        params={"bound": "single", "alpha": 30, "v_scale": 70},
        custom_actions=[
            {"type": "setSeg", "segId": "mb-bnd", "value": "single"},
            {"type": "setSlider", "id": "mb-v", "value": 70},
            {"type": "setSlider", "id": "mb-a", "value": 30},
            {"type": "snapshot", "tag": "single_30"},
        ],
    )
    st_s = mb_single["states"][1]
    vv = st_s["elements"]["mb-vvec"]["attrs"]
    rd = st_s["elements"]["mb-rad"]["attrs"]
    vdx = float(vv["x2"]) - float(vv["x1"])
    vdy = float(vv["y2"]) - float(vv["y1"])
    rdx = float(rd["x2"]) - float(rd["x1"])
    rdy = float(rd["y2"]) - float(rd["y1"])
    assert abs(vdx * rdx + vdy * rdy) < 1.0, "Entry velocity must be orthogonal to radius vector"
    out1 = st_s["byIdText"]["mb-out1"]
    out2 = st_s["byIdText"]["mb-out2"]
    th_txt = st_s["byIdText"]["mb-th-txt"]
    assert "θ = 2α" not in out2, f"Contradictory 'θ = 2α' text still present: {out2!r}"
    assert "120°" in out2, f"Expected '120°' in out2: {out2!r}"
    m_out1 = re.search(r"θ\s*=\s*(\d+(?:\.\d+)?)°", out1)
    m_tht = re.search(r"θ\s*=\s*(\d+(?:\.\d+)?)°", th_txt)
    assert m_out1 and m_tht, f"Missing θ angle in out1={out1!r} / th_txt={th_txt!r}"
    assert abs(float(m_out1.group(1)) - 120.0) < 1.5, f"Expected θ=120° for α=30°, got {out1!r}"
    assert abs(float(m_tht.group(1)) - 120.0) < 1.5, f"Expected θ=120° in SVG label, got {th_txt!r}"
    traj_el = st_s["elements"]["mb-traj"]
    d_traj = traj_el["attrs"].get("d", "")
    m_pts = re.findall(r"[-+]?\d+(?:\.\d+)?", d_traj)
    assert len(m_pts) >= 7, f"Invalid #mb-traj arc path: {d_traj!r}"
    x_start, y_start = float(m_pts[0]), float(m_pts[1])
    x_end, y_end = float(m_pts[-2]), float(m_pts[-1])
    cx_c, cy_c = float(rd["x2"]), float(rd["y2"])
    a1 = math.atan2(y_start - cy_c, x_start - cx_c)
    a2 = math.atan2(y_end - cy_c, x_end - cx_c)
    diff = abs(math.degrees(a2 - a1)) % 360.0
    sweep = min(diff, 360.0 - diff)
    assert abs(sweep - 120.0) < 3.0, f"#mb-traj arc angle {sweep:.1f}° disagrees with θ=120°"

    # 2. math_cong_transform_v1 (rotation mode): |OA|==|OB|, |OC'|==|OD'|, and ∠AOC'==∠BOD' (|AC'|==|BD'|)
    cg_actions = [{"type": "setSeg", "segId": "cg-mode", "value": "rotation"}]
    for deg in (0, 30, 60, 90):
        cg_actions.append({"type": "setSlider", "id": "cg-rot", "value": deg})
        cg_actions.append({"type": "snapshot", "tag": f"rot_{deg}"})
    cg_res = _exec_single_template(
        "math_cong_transform_v1", params={"mode": "rotation"}, custom_actions=cg_actions
    )
    for st in cg_res["states"][1:]:
        rot_grp = st["elements"]["cg-rot-grp"]
        assert st["elements"]["cg-g-rot"]["display"] != "none"
        ac = st["elements"]["cg-rot-ac"]["attrs"]
        bd = st["elements"]["cg-rot-bd"]["attrs"]
        ax, ay, cx, cy = float(ac["x1"]), float(ac["y1"]), float(ac["x2"]), float(ac["y2"])
        bx, by, dx, dy = float(bd["x1"]), float(bd["y1"]), float(bd["x2"]), float(bd["y2"])
        ox, oy = 320.0, 200.0
        oa = math.hypot(ax - ox, ay - oy)
        ob = math.hypot(bx - ox, by - oy)
        oc = math.hypot(cx - ox, cy - oy)
        od = math.hypot(dx - ox, dy - oy)
        len_ac = math.hypot(cx - ax, cy - ay)
        len_bd = math.hypot(dx - bx, dy - by)
        assert abs(oa - ob) < 1.5, f"{st['tag']}: |OA|={oa:.2f} != |OB|={ob:.2f}"
        assert abs(oc - od) < 1.5, f"{st['tag']}: |OC'|={oc:.2f} != |OD'|={od:.2f}"
        assert abs(len_ac - len_bd) < 1.5, (
            f"{st['tag']}: hand-in-hand segments unequal |AC'|={len_ac:.2f} vs |BD'|={len_bd:.2f}"
        )
        cos_aoc = ((ax - ox) * (cx - ox) + (ay - oy) * (cy - oy)) / (oa * oc)
        cos_bod = ((bx - ox) * (dx - ox) + (by - oy) * (dy - oy)) / (ob * od)
        ang_aoc = math.degrees(math.acos(max(-1.0, min(1.0, cos_aoc))))
        ang_bod = math.degrees(math.acos(max(-1.0, min(1.0, cos_bod))))
        assert abs(ang_aoc - ang_bod) < 1.5, (
            f"{st['tag']}: apex angles unequal ∠AOC'={ang_aoc:.2f}° vs ∠BOD'={ang_bod:.2f}°"
        )
        assert "rotate(" in rot_grp["attrs"].get("transform", "")

    # 3a. prob_dist_family_explorer_v1 (pois mode, λ=20, right tail, α=0.05): qR >= 25 (no 1.64 fallback)
    pd_pois = _exec_single_template(
        "prob_dist_family_explorer_v1",
        custom_actions=[
            {"type": "setSeg", "segId": "pd-dist", "value": "pois"},
            {"type": "setSeg", "segId": "pd-tail", "value": "right"},
            {"type": "setSlider", "id": "pd-p1", "value": 200},
            {"type": "setSlider", "id": "pd-alpha", "value": 5},
            {"type": "snapshot", "tag": "pois_20"},
        ],
    )
    st_p = pd_pois["states"][1]
    q_txt = st_p["byIdText"]["pd-k-q"]
    cl_txt = st_p["byIdText"]["pd-clbl"]
    for txt in (q_txt, cl_txt, st_p["byIdText"]["pd-k-ex"], st_p["byIdText"]["pd-k-vr"]):
        assert not re.search(r"\b(NaN|Infinity|undefined)\b", txt), (
            f"Bad token in pois KPI: {txt!r}"
        )
    m_q = re.search(r"[-+]?\d+(?:\.\d+)?", q_txt)
    assert m_q and float(m_q.group(0)) >= 25.0, (
        f"Poisson(20) right 0.05 quantile fell back: {q_txt!r}"
    )

    # 3b. prob_dist_family_explorer_v1 (binom mode): continuous E(X) & p across p2=1.0 -> 1.1 (no cliff jump)
    pd_binom = _exec_single_template(
        "prob_dist_family_explorer_v1",
        custom_actions=[
            {"type": "setSeg", "segId": "pd-dist", "value": "binom"},
            {"type": "setSlider", "id": "pd-p1", "value": 100},
            {"type": "setSlider", "id": "pd-p2", "value": 10},
            {"type": "snapshot", "tag": "binom_p2_10"},
            {"type": "setSlider", "id": "pd-p2", "value": 11},
            {"type": "snapshot", "tag": "binom_p2_11"},
            {"type": "setSlider", "id": "pd-p2", "value": 12},
            {"type": "snapshot", "tag": "binom_p2_12"},
        ],
    )
    ex_vals: list[float] = []
    for st in pd_binom["states"][1:]:
        m_ex = re.search(r"[-+]?\d+(?:\.\d+)?", st["byIdText"]["pd-k-ex"])
        assert m_ex, f"Missing binom E(X) in {st['byIdText']['pd-k-ex']!r}"
        ex_vals.append(float(m_ex.group(0)))
    assert abs(ex_vals[1] - ex_vals[0]) < 1.5 and abs(ex_vals[2] - ex_vals[1]) < 1.5, (
        f"Binomial E(X) jumped discontinuously across p2=1.0->1.1->1.2: {ex_vals}"
    )

    # 4. ucalc_series_convergence_radius_v1 (power mode, usr-x=-26 => x=-1.30): bars clipped or <= 400
    usr_res = _exec_single_template(
        "ucalc_series_convergence_radius_v1",
        custom_actions=[
            {"type": "setSeg", "segId": "usr-mode", "value": "power"},
            {"type": "setSlider", "id": "usr-x", "value": -26},
            {"type": "snapshot", "tag": "power_neg130"},
        ],
    )
    st_u = usr_res["states"][1]
    bar_rects = [
        g for g in st_u["allSvgGeom"] if g["tag"] == "rect" and g.get("parentId") == "usr-bars"
    ]
    assert bar_rects, "Expected dynamic bar <rect> elements inside #usr-bars"
    for r in bar_rects:
        y = float(r["attrs"].get("y", "0"))
        h = float(r["attrs"].get("height", "0"))
        w = float(r["attrs"].get("width", "0"))
        assert w > 0.0 and h >= 0.0
        assert r["clipped"] or (0.0 <= y and y + h <= 400.0), (
            f"Bar rect overflows viewBox unclipped: y={y}, h={h}, clipped={r['clipped']}"
        )
