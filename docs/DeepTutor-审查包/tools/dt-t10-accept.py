#!/usr/bin/env python
"""T10 acceptance: import-quality spot check through the deployed UI.

Drives the real KB page (``/knowledge-bases/MIT微积分-Strang``), opens the
"导入质量抽查" panel, samples five pages, compares each page at 0 / 50 / 100 %
on the shared seam, records the reviewer's verdict through the panel itself,
then checks the reduced-motion fallback and 390/1440 overflow.

The verdicts recorded here are the ones a human reviewer reached by looking at
the rendered page next to the parsed text (see
``DeepTutor-审查包/33-T10-导入质量抽查-20261029.md``). This script only replays
them so the log is produced by the deployed flow rather than by the CLI.

Evidence: ``data/.t10-accept.json``; screenshots ``preview/t10-*.png``.

    python tools/dt-t10-accept.py
"""

from __future__ import annotations

import asyncio
import base64
import importlib.util
import json
import time
import urllib.parse
from pathlib import Path

import websockets

HERE = Path(__file__).resolve().parent
HOME = HERE.parent
PREVIEW = HOME / "preview"
OUT = HOME / "data" / ".t10-accept.json"
APP = "http://127.0.0.1:3782"
KB = "MIT微积分-Strang"
SOURCE = "MIT微积分.pdf"
PORT = 9446
TOKEN_FILE = HOME / "data" / ".l2-token.txt"

#: page -> issue types this reviewer confirmed (English enum from the API).
JUDGMENT = {
    23: ["caption_missing"],
    198: ["formula_lost"],
    403: ["formula_lost", "caption_missing"],
    670: ["formula_lost", "other"],
    686: ["formula_lost", "other"],
}


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


dc = _load(HERE / "dt-design-check.py", "dt_design_check")
CDP = dc.CDP

STATE_JS = r"""
(() => {
  const panel = document.querySelector('[data-parse-compare]');
  if (!panel) return { open: false };
  const surface = panel.querySelector('[data-parse-compare-surface]');
  const left = panel.querySelector('[data-parse-compare-original]');
  const right = panel.querySelector('[data-parse-compare-parsed]');
  const slider = panel.querySelector('[role=slider]');
  const img = left && left.querySelector('img');
  const rect = surface.getBoundingClientRect();
  const pageInput = panel.querySelector('header input[type=number]');
  const pageText = (panel.querySelector('header label') || {}).innerText || '';
  const countMatch = pageText.match(/\/\s*(\d+)/);
  return {
    open: true,
    ratio: Number(slider.getAttribute('aria-valuenow')),
    valueText: slider.getAttribute('aria-valuetext'),
    page: Number(pageInput.value),
    pageCount: countMatch ? Number(countMatch[1]) : null,
    image: img ? { naturalWidth: img.naturalWidth, complete: img.complete } : null,
    textChars: (right.innerText || '').trim().length,
    imageError: (left.innerText || '').includes('无法') ? left.innerText.trim().slice(0, 80) : '',
    surface: { x: rect.x, y: rect.y, w: rect.width, h: rect.height },
    chips: [...panel.querySelectorAll('[data-issue-type]')].map((b) => ({
      type: b.dataset.issueType, pressed: b.getAttribute('aria-pressed'),
    })),
    buttons: [...panel.querySelectorAll('[data-verdict]')].map((b) => b.dataset.verdict),
    hints: [...panel.querySelectorAll('ul li')].slice(0, 3).map((li) => (li.innerText || '').trim().slice(0, 90)),
    reduced: panel.innerText.includes('已减少动态效果') || panel.innerText.includes('Reduced motion'),
  };
})()"""

PANEL_JS = r"""
(() => {
  const root = document.querySelector('[data-quality-review]');
  if (!root) return { present: false };
  return {
    present: true,
    open: root.open,
    text: (root.innerText || '').replace(/\s+\n/g, '\n').trim().slice(0, 900),
    hasSample: !!root.querySelector('[data-action=sample]'),
  };
})()"""


async def press_key(cdp, key: str, code: str, key_code: int) -> None:
    await cdp.call("Input.dispatchKeyEvent", type="keyDown", key=key, code=code,
                   windowsVirtualKeyCode=key_code, nativeVirtualKeyCode=key_code)
    await cdp.call("Input.dispatchKeyEvent", type="keyUp", key=key, code=code,
                   windowsVirtualKeyCode=key_code, nativeVirtualKeyCode=key_code)


async def drag_to(cdp, ratio: float) -> dict:
    """Drag the seam with real mouse input over the compare surface."""
    state = await cdp.eval(STATE_JS)
    surface = state.get("surface")
    if not surface:
        return {"ok": False, "why": "no surface"}
    y = surface["y"] + surface["h"] // 2
    start_x = surface["x"] + int(surface["w"] * 0.5)
    target_x = surface["x"] + max(2, min(surface["w"] - 2, int(surface["w"] * ratio / 100)))
    await cdp.call("Input.dispatchMouseEvent", type="mousePressed", x=start_x, y=y,
                   button="left", buttons=1, clickCount=1)
    await cdp.call("Input.dispatchMouseEvent", type="mouseMoved", x=target_x, y=y,
                   button="left", buttons=1)
    await asyncio.sleep(0.15)
    await cdp.call("Input.dispatchMouseEvent", type="mouseReleased", x=target_x, y=y,
                   button="left", buttons=0, clickCount=1)
    await asyncio.sleep(0.35)
    return await cdp.eval(STATE_JS)


async def shoot(cdp, name: str) -> str:
    data = await cdp.call("Page.captureScreenshot", format="png")
    path = PREVIEW / name
    path.write_bytes(base64.b64decode(data["data"]))
    return str(path)


async def wait_for(cdp, expr: str, timeout: float = 20.0, interval: float = 0.4):
    end = time.time() + timeout
    while time.time() < end:
        value = await cdp.eval(expr)
        if value:
            return value
        await asyncio.sleep(interval)
    return None


async def open_panel(cdp) -> dict:
    """Select the document in the file list and expand the review panel."""
    clicked = await cdp.eval(
        "(() => { const b = document.querySelector('button[aria-label=%s]');"
        " if (!b) return false; b.click(); return true; })()" % json.dumps(SOURCE)
    )
    await asyncio.sleep(1.5)
    await cdp.eval("document.querySelector('[data-quality-review] > summary')?.click()")
    await asyncio.sleep(1.2)
    await wait_for(cdp, "!!document.querySelector('[data-quality-review] [data-action=sample]')", 20)
    return {"doc_clicked": clicked, "panel": await cdp.eval(PANEL_JS)}


async def review_one(cdp, page: int, shot: bool) -> dict:
    """Compare one page at three positions, then record the reviewer's verdict."""
    before = await cdp.eval(STATE_JS)
    if not before.get("open"):
        return {"page": page, "ok": False, "why": "compare surface not open"}
    await wait_for(cdp, "(document.querySelector('[data-parse-compare] [data-parse-compare-parsed]').innerText||'').trim().length > 0", 15)
    # The page image is fetched with auth; poll rather than sleep a fixed time.
    await wait_for(cdp, "!!document.querySelector('[data-parse-compare-original] img')?.naturalWidth", 20)

    left = await drag_to(cdp, 0)
    middle = await drag_to(cdp, 50)
    shot_middle = await shoot(cdp, f"t10-compare-{page}-50.png") if shot else ""
    right = await drag_to(cdp, 100)

    await cdp.eval("document.querySelector('[data-parse-compare] [role=slider]').focus()")
    before_key = (await cdp.eval(STATE_JS)).get("ratio")
    await press_key(cdp, "ArrowLeft", "ArrowLeft", 37)
    await press_key(cdp, "ArrowLeft", "ArrowLeft", 37)
    await asyncio.sleep(0.3)
    after_key = (await cdp.eval(STATE_JS)).get("ratio")

    picked = []
    for kind in JUDGMENT.get(page, []):
        clicked = await cdp.eval(
            "(() => { const b = document.querySelector('[data-parse-compare] [data-issue-type=%s]');"
            " if (!b) return false; b.click(); return true; })()" % json.dumps(kind)
        )
        picked.append({"type": kind, "clicked": clicked})
    await asyncio.sleep(0.3)
    pressed = [c["type"] for c in (await cdp.eval(STATE_JS)).get("chips", []) if c["pressed"] == "true"]

    await cdp.eval("document.querySelector('[data-parse-compare] [data-verdict=issue]')?.click()")
    # Saving closes the overlay and advances to the next sampled page.
    advanced = await wait_for(
        cdp,
        "(() => { const p = document.querySelector('[data-parse-compare]');"
        " return !p || Number(p.querySelector('header input[type=number]').value) !== %d; })()" % page,
        20,
    )
    return {
        "page": page,
        "ok": True,
        "imageWidth": (middle.get("image") or {}).get("naturalWidth"),
        "textChars": middle.get("textChars"),
        "pageCount": middle.get("pageCount"),
        "left": {"ratio": left.get("ratio"), "valueText": left.get("valueText")},
        "middle": {"ratio": middle.get("ratio"), "valueText": middle.get("valueText")},
        "right": {"ratio": right.get("ratio"), "valueText": right.get("valueText")},
        "keyboard": {"before": before_key, "after": after_key},
        "picked": picked,
        "pressed": pressed,
        "hints": middle.get("hints"),
        "advanced": bool(advanced),
        "shot": shot_middle,
    }


async def set_page_field(cdp, page: int) -> None:
    await cdp.eval(
        "(() => { const input = document.querySelector('[data-quality-review] input[type=number]');"
        " const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;"
        " setter.call(input, '%d');"
        " input.dispatchEvent(new Event('input', { bubbles: true }));"
        " return input.value; })()" % page
    )
    await asyncio.sleep(0.2)


async def open_manual_page(cdp, page: int) -> bool:
    """Open one page through the panel's own page field (the specified page)."""
    await set_page_field(cdp, page)
    await cdp.eval("document.querySelector('[data-quality-review] [data-action=open-page]')?.click()")
    opened = await wait_for(
        cdp,
        "(() => { const p = document.querySelector('[data-parse-compare]');"
        " return !!p && Number(p.querySelector('header input[type=number]').value) === %d; })()" % page,
        20,
    )
    return bool(opened)


async def main() -> None:
    PREVIEW.mkdir(exist_ok=True)
    try:
        dc.targets(PORT)
        proc = None
    except Exception:
        proc = dc.launch_edge(PORT)
    page = dc.ensure_page(PORT)
    token = TOKEN_FILE.read_text(encoding="utf-8").strip()

    result: dict = {"when": time.strftime("%Y-%m-%dT%H:%M:%S"), "kb": KB, "source": SOURCE}
    async with websockets.connect(page["webSocketDebuggerUrl"], max_size=2**26) as ws:
        cdp = CDP(ws)
        await cdp.call("Network.enable")
        await cdp.call("Page.enable")
        await cdp.call("Network.setCookie", name="dt_token", value=token,
                       domain="127.0.0.1", path="/", httpOnly=True)
        await cdp.call("Emulation.setDeviceMetricsOverride", width=1440, height=900,
                       deviceScaleFactor=1, mobile=False)
        await cdp.call("Page.navigate", url=f"{APP}/knowledge-bases/" + urllib.parse.quote(KB))
        await asyncio.sleep(8)

        result["opened"] = await open_panel(cdp)
        await shoot(cdp, "t10-panel-1440.png")

        # "抽查 5 页" with page 23 typed in: explicit page inside the five-page
        # budget, the rest seeded random. Same recipe the CLI used.
        await set_page_field(cdp, 23)
        await cdp.eval("document.querySelector('[data-quality-review] [data-action=sample]')?.click()")
        await wait_for(cdp, "!!document.querySelector('[data-parse-compare]')", 25)
        first = await cdp.eval(STATE_JS)
        result["sample_first_page"] = first.get("page")
        result["sampled_chips"] = await cdp.eval(
            "[...document.querySelectorAll('[data-quality-review] [role=group] button')]"
            ".map((b) => (b.getAttribute('aria-label') || b.innerText || '').trim())"
        )

        pages: list[dict] = []
        expected = sorted(JUDGMENT)
        for index, want in enumerate(expected):
            current = await cdp.eval(STATE_JS)
            if not current.get("open"):
                # The previous verdict closed the overlay; reopen deliberately.
                await open_manual_page(cdp, want)
            elif current.get("page") != want:
                await cdp.eval("(() => { const b = [...document.querySelectorAll('[data-parse-compare] header button')].at(-1); b?.click(); return !!b; })()")
                await asyncio.sleep(0.4)
                await open_manual_page(cdp, want)
            pages.append(await review_one(cdp, want, shot=index == 0))
        result["pages"] = pages
        result["panel_after"] = await cdp.eval(PANEL_JS)

        # Narrow viewport: the panel must not overflow on a phone width.
        await cdp.call("Emulation.setDeviceMetricsOverride", width=390, height=844,
                       deviceScaleFactor=1, mobile=True)
        await asyncio.sleep(1.2)
        result["narrow"] = await cdp.eval(
            "({overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,"
            " panel: !!document.querySelector('[data-quality-review]')})"
        )
        await open_manual_page(cdp, 23)
        await wait_for(cdp, "!!document.querySelector('[data-parse-compare-original] img')?.naturalWidth", 20)
        await shoot(cdp, "t10-compare-390.png")
        await cdp.call("Emulation.setDeviceMetricsOverride", width=1440, height=900,
                       deviceScaleFactor=1, mobile=False)
        await asyncio.sleep(0.8)
        await cdp.eval("(() => { const b = [...document.querySelectorAll('[data-parse-compare] header button')].at(-1); b?.click(); return !!b; })()")
        await asyncio.sleep(0.5)

        # Reduced motion: the seam becomes three buttons, no drag surface.
        await cdp.call("Emulation.setEmulatedMedia",
                       features=[{"name": "prefers-reduced-motion", "value": "reduce"}])
        await cdp.call("Page.reload")
        await asyncio.sleep(8)
        await open_panel(cdp)
        await open_manual_page(cdp, 23)
        reduced = await cdp.eval(r"""
        (() => {
          const panel = document.querySelector('[data-parse-compare]');
          if (!panel) return { open: false };
          const surface = panel.querySelector('[data-parse-compare-surface]');
          const group = panel.querySelector('[role=group]');
          const segments = group ? [...group.querySelectorAll('button')].map((b) => ({
            text: (b.innerText || '').trim(), active: b.getAttribute('aria-pressed'),
          })) : [];
          return {
            open: true,
            segments,
            hint: (panel.innerText || '').split('\n').filter((l) => /动态效果|Reduced/.test(l)),
            cursor: getComputedStyle(surface).cursor,
            valueText: panel.querySelector('[role=slider]')?.getAttribute('aria-valuetext'),
          };
        })()""")
        result["reduced"] = reduced
        result["shot_reduced"] = await shoot(cdp, "t10-reduced-1440.png")

        await cdp.call("Emulation.setEmulatedMedia", features=[])
        await cdp.call("Emulation.setDeviceMetricsOverride", width=1440, height=900,
                       deviceScaleFactor=1, mobile=False)
        await asyncio.sleep(1.0)
        result["wide"] = await cdp.eval(
            "({overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth})"
        )

    if proc is not None:
        proc.terminate()
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "opened"}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    asyncio.run(main())
