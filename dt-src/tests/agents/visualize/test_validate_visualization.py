import pytest

from deeptutor.agents.visualize.utils import validate_visualization

VALID_MINDMAP = """mindmap
  root((Cell biology))
    Organelles
      Mitochondria
    Transport
"""


def test_mindmap_validation_accepts_hierarchical_root() -> None:
    ok, error = validate_visualization(VALID_MINDMAP, "mindmap")

    assert ok is True, error
    assert error == ""


def test_mindmap_validation_rejects_wrong_keyword() -> None:
    ok, error = validate_visualization("graph TD\n  A-->B", "mindmap")

    assert ok is False
    assert "start with the `mindmap` keyword" in error


def test_mindmap_validation_requires_exact_keyword_case() -> None:
    ok, error = validate_visualization(
        "Mindmap\n  Root\n    Child",
        "mindmap",
    )

    assert ok is False
    assert "start with the `mindmap` keyword" in error


def test_mindmap_validation_rejects_multiple_roots() -> None:
    ok, error = validate_visualization(
        "mindmap\n  Root A\n    Child\n  Root B\n    Child",
        "mindmap",
    )

    assert ok is False
    assert "exactly one non-empty root" in error


def test_mindmap_validation_rejects_root_without_children() -> None:
    ok, error = validate_visualization("mindmap\n  Root only", "mindmap")

    assert ok is False
    assert "at least one child branch" in error


def test_mindmap_validation_rejects_markdown_fence() -> None:
    ok, error = validate_visualization(f"```mermaid\n{VALID_MINDMAP}```", "mindmap")

    assert ok is False
    assert "without a Markdown fence" in error


@pytest.mark.parametrize("code", ["mindmap", "mindmap\n  %% no nodes", "mindmap\n\n"])
def test_mindmap_validation_rejects_missing_root(code: str) -> None:
    ok, error = validate_visualization(code, "mindmap")
    assert ok is False
    assert "exactly one non-empty root" in error


def test_mindmap_validation_rejects_child_before_root() -> None:
    ok, error = validate_visualization("mindmap\n    Early child\n  Root\n    Child", "mindmap")
    assert ok is False
    assert "exactly one non-empty root" in error


def test_p0_1_static_canvas_move_to_single_arg_and_svg_typos_auto_repaired() -> None:
    from deeptutor.agents.visualize.utils import (
        audit_inline_script_safety,
        audit_visualization_payload,
        extract_html_document,
        normalize_html_boilerplate,
        repair_canvas_and_svg_typos,
    )

    broken_canvas_html = (
        "<!doctype html><html><head><meta name=\"viewport\" content=\"width=device-width\"></head>"
        "<body>"
        "<svg viewbox=\"0 0 100 40\"><text fill=\"var(--dt-fg)\">MVT</text></svg>"
        "<canvas id=\"cv\" width=\"420\" height=\"260\"></canvas>"
        "<label for=\"c\">c</label><input id=\"c\" type=\"range\" min=\"0\" max=\"1\" value=\"0.5\">"
        "<button id=\"rst\">重置</button>"
        "<script>"
        "const cv = document.getElementById('cv');"
        "const ctx = cv.getContext('2d');"
        "const p0 = [20, 180]; const p1 = { x: 320, y: 60 };"
        "function draw() {"
        "  ctx.moveTo(p0);"
        "  ctx.lineTo(p1);"
        "  ctx.lineTo(360; 40);"
        "  ctx.stroke();"
        "}"
        "document.getElementById('rst').onclick = draw;"
        "draw();"
        "</script></body></html>"
    )

    fixed, fixes = repair_canvas_and_svg_typos(broken_canvas_html)
    assert any("viewBox" in f for f in fixes)
    assert any("moveTo" in f for f in fixes)
    assert any("lineTo" in f for f in fixes)
    assert any("beginPath" in f for f in fixes)
    assert 'viewBox="0 0 100 40"' in fixed
    assert '__dtSafeCanvasPt(ctx,"moveTo",p0)' in fixed
    assert '__dtSafeCanvasPt(ctx,"lineTo",p1)' in fixed
    assert "ctx.lineTo(360, 40)" in fixed
    assert "ctx.beginPath()" in fixed

    # Idempotent on repeated normalization
    norm1 = normalize_html_boilerplate(broken_canvas_html, inject_viewport=True)
    norm2 = normalize_html_boilerplate(norm1, inject_viewport=True)
    assert norm1 == norm2

    # Passes full audit after static auto-repair
    report = audit_visualization_payload(broken_canvas_html, "html", attempt=1)
    assert report.ok is True, report.error
    assert report.auto_repaired is True
    assert "__dtSafeCanvasPt" in report.normalized_payload

    # Static JS safety catches unbalanced brackets, undeclared ctx, and missing DOM ID
    unbalanced = (
        "<!doctype html><html><head><meta name='viewport' content='width=device-width'></head>"
        "<body><button>Reset</button><script>function f(){ if (true) { return 1; </script></body></html>"
    )
    bad_hard, bad_soft = audit_inline_script_safety(unbalanced, attempt=1)
    assert any("unclosed" in issue.lower() for issue in bad_hard + bad_soft)

    missing_dom = (
        "<!doctype html><html><head><meta name='viewport' content='width=device-width'></head>"
        "<body><button>Reset</button><script>const v = document.getElementById('ghostSlider').value;</script></body></html>"
    )
    dom_hard, dom_soft = audit_inline_script_safety(missing_dom, attempt=1)
    assert any("ghostSlider" in issue for issue in dom_hard + dom_soft)

    undeclared_ctx = (
        "<!doctype html><html><head><meta name='viewport' content='width=device-width'></head>"
        "<body><canvas id='cv'></canvas><button>Reset</button>"
        "<script>ctx.beginPath(); ctx.moveTo(0, 0); ctx.lineTo(10, 10); ctx.stroke();</script></body></html>"
    )
    ctx_hard, ctx_soft = audit_inline_script_safety(undeclared_ctx, attempt=1)
    assert any("ctx" in issue for issue in ctx_hard + ctx_soft)

    # Robust HTML extraction from bare fences, prose wrappers, JSON, and unclosed fences
    doc = "<!doctype html><html><body><div>OK</div></body></html>"
    assert extract_html_document(f"Here is the fixed widget:\n```\n{doc}\n```") == doc
    assert extract_html_document(f"```html\n{doc}") == doc
    assert extract_html_document(f'{{"html": "{doc}"}}') == doc
    assert extract_html_document(f"Fixed!\n{doc}\nDone.") == doc


@pytest.mark.asyncio
async def test_p0_1_visualize_guide_and_show_inline_visual_guard_canvas_move_to() -> None:
    from deeptutor.core.context import UnifiedContext
    from deeptutor.visualizers.tool import ShowInlineVisualTool, VisualizeGuideTool

    guide_zh = await VisualizeGuideTool().execute(kind="auto", _language="zh")
    assert guide_zh.success is True
    assert "ctx.moveTo(x, y)" in guide_zh.content
    assert "ctx.lineTo(x, y)" in guide_zh.content

    ctx = UnifiedContext(user_message="拉格朗日中值定理可交互图解")
    broken_mvt = (
        "<!doctype html><html><head><meta name='viewport' content='width=device-width'></head>"
        "<body><canvas id='cv' width='400' height='240'></canvas>"
        "<label for='c'>点 c</label><input id='c' type='range' min='0' max='1' step='0.01' value='0.5'>"
        "<button id='rst'>重置</button>"
        "<script>"
        "const cv = document.getElementById('cv'); const ctx = cv.getContext('2d');"
        "const pt = [30, 180]; ctx.moveTo(pt); ctx.lineTo(350, 60); ctx.stroke();"
        "document.getElementById('rst').onclick = () => {};"
        "</script></body></html>"
    )
    res = await ShowInlineVisualTool().execute(
        _visualize_context=ctx,
        title="拉格朗日中值定理交互演示",
        visualizer="html",
        payload=broken_mvt,
        _language="zh",
    )
    assert res.success is True, res.content
    submitted = res.metadata["inline_visual"]["payload"]["data"]
    assert '__dtSafeCanvasPt(ctx,"moveTo",pt)' in submitted
    assert "ctx.beginPath()" in submitted


def test_p0_1_js_lexer_edge_cases_complex_receivers_and_standalone_svg_viewbox() -> None:
    from deeptutor.agents.visualize.utils import (
        audit_inline_script_safety,
        audit_visualization_payload,
        repair_canvas_and_svg_typos,
    )

    # Valid JS with postfix ++ division AND regex after closing brace must NOT false-positive
    valid_tricky_js = (
        "<!doctype html><html><head><meta name='viewport' content='width=device-width'></head>"
        "<body><canvas id='c'></canvas><button aria-label='r'>Reset</button><script>\n"
        "const {\n  ctx,\n  width,\n} = { ctx: document.getElementById('c').getContext('2d'), width: 300 };\n"
        "let i = 1, j = 2;\n"
        "const slope = (i++ / 2) + j / 3;\n"
        "if (width > 0) { console.log(slope); }\n"
        "/['\"]/g.test('a');\n"
        "ctx.beginPath(); ctx.moveTo(0, slope); ctx.lineTo(10, 20); ctx.stroke();\n"
        "</script></body></html>"
    )
    hard, soft = audit_inline_script_safety(valid_tricky_js, attempt=1)
    assert hard == [] and soft == []

    # Commented-out ctx declaration must NOT mask genuinely undeclared ctx usage
    commented_ctx = (
        "<!doctype html><html><head><meta name='viewport' content='width=device-width'></head>"
        "<body><canvas id='c'></canvas><button aria-label='r'>Reset</button><script>\n"
        "// const ctx = document.getElementById('c').getContext('2d');\n"
        "ctx.beginPath(); ctx.moveTo(0, 0); ctx.lineTo(10, 10); ctx.stroke();\n"
        "</script></body></html>"
    )
    commented_hard, _ = audit_inline_script_safety(commented_ctx, attempt=1)
    assert any("ctx" in err for err in commented_hard)

    # Indexed / call-expression receivers, this.ctx missing beginPath(), and "use strict" preservation
    complex_canvas = (
        "<!doctype html><html><body><script>\n"
        '"use strict";\n'
        "const ctxs = [c.getContext('2d')];\n"
        "ctxs[0].moveTo(pt);\n"
        "canvas.getContext('2d').lineTo(pt2);\n"
        "this.ctx.moveTo(10, 20); this.ctx.lineTo(30, 40); this.ctx.stroke();\n"
        "</script></body></html>"
    )
    fixed, notes = repair_canvas_and_svg_typos(complex_canvas)
    assert fixed.splitlines()[1].strip() == '"use strict";'
    assert '__dtSafeCanvasPt(ctxs[0],"moveTo",pt)' in fixed
    assert """__dtSafeCanvasPt(canvas.getContext('2d'),"lineTo",pt2)""" in fixed
    assert "this.ctx.beginPath();this.ctx.moveTo(10, 20)" in fixed
    assert "Number.isFinite" in fixed
    assert len(notes) >= 2

    # Standalone SVG lowercase viewbox attribute is auto-repaired in audit_visualization_payload
    svg_report = audit_visualization_payload(
        '<svg viewbox="0 0 240 120"><title>T</title><desc>D</desc><text x="10" y="24" fill="var(--foreground)">MVT</text></svg>',
        "svg",
        attempt=1,
    )
    assert svg_report.ok is True, svg_report.error
    assert svg_report.auto_repaired is True
    assert 'viewBox="0 0 240 120"' in svg_report.normalized_payload


def test_masked_method_chains_keep_canvas_checks_and_line_numbers():
    from deeptutor.agents.visualize.utils import audit_inline_script_safety

    chain = "plot" + ".style('muted')" * 12 + "['ink']"
    hard, soft = audit_inline_script_safety(
        "<script>\n" + chain + ".render();\n" + chain + ".lineTo(0);\n</script>",
        attempt=1,
    )
    assert any("line 3:" in issue and "lineTo" in issue for issue in hard + soft)
    hard, _ = audit_inline_script_safety("<script>\nlet a = 2;\nif (a) {\n</script>", attempt=1)
    assert any("line 3:" in issue and "unclosed" in issue for issue in hard)
