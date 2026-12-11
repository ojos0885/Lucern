"""Comprehensive tests for M8-B Visualizer Kit v2 validators, repair loop, fallback, and Tier B judge."""

from __future__ import annotations

import json
from pathlib import Path
import random
from types import SimpleNamespace
from typing import Any

import pytest

import deeptutor.agents.chat.agentic_pipeline as chat_pipeline
from deeptutor.agents.visualize.capability import VisualizeCapability
from deeptutor.agents.visualize.utils import (
    audit_anti_slop,
    audit_svg_text_legibility,
    audit_visualization_payload,
    build_fallback_html,
    check_html_structure_and_refs,
    escape_katex_lt_in_html,
    find_katex_lt_hazards,
    validate_and_audit_visualization,
)
from deeptutor.core.context import UnifiedContext
from deeptutor.core.stream import StreamEvent, StreamEventType
from deeptutor.eval.budget import DAILY_LIMIT, EvaluationBudget
from deeptutor.eval.visual_judge import (
    IMAGE_TOKEN_GUARD_RESERVE,
    build_blind_messages,
    judge_blind_pair,
    load_blind_cases,
    permute_blind_pair,
    reserve_visual_judge_budget,
    score_blind_verdict,
)
from deeptutor.runtime.stream_bus import StreamBus
import deeptutor.services.llm.config as llm_config_module
from deeptutor.visualizers.protocol import VISUALIZATION_RESULT_KEY
from deeptutor.visualizers.registry import VisualizerRegistry
from deeptutor.visualizers.store import VisualizerStore
from deeptutor.visualizers.tool import SubmitVisualizationTool


def _registry(tmp_path: Path) -> VisualizerRegistry:
    return VisualizerRegistry(
        store=VisualizerStore(
            root=tmp_path / "visualizers",
            state_file=tmp_path / "settings" / "visualizers.json",
        )
    )


# ── Rule 1: 27 adversarial KaTeX `<letter` cases ─────────────────────────────

RULE1_HAZARD_CASES = [
    ("inline_lt_t", "<p>$0 <t < T$</p>", "$0 &lt;t < T$"),
    ("inline_lt_p", "<p>$0<p<1$</p>", "$0&lt;p<1$"),
    ("inline_lt_n_with_gt", "<p>$x<n$ and $y>0$</p>", "$x&lt;n$ and $y>0$"),
    ("display_double_dollar", "<div>$$P(X<x)$$</div>", "$$P(X&lt;x)$$"),
    ("paren_math", "<p>Check \\(a<b\\) holds.</p>", "\\(a&lt;b\\)"),
    ("bracket_math", "<div>\\[u<v\\]</div>", "\\[u&lt;v\\]"),
    ("tight_lt_b", "<p>$a<b$</p>", "$a&lt;b$"),
    ("currency_then_math", "<p>First $5</p><p>Then $0<t<T$</p>", "$0&lt;t&lt;T$"),
    ("two_hazards_in_line", "<p>$x<y$ and $z<w$</p>", "$x&lt;y$ and $z&lt;w$"),
    ("custom_tag_attr_plus_math", '<my-card data-v="$a<b$"><p>$c<d$</p></my-card>', "$c&lt;d$"),
    ("multiline_display", "<div>$$\na<b\n$$</div>", "a&lt;b"),
    ("subscript_lt", "<p>$a_i<b_j$</p>", "$a_i&lt;b_j$"),
    ("escaped_dollar_then_math", "<p>Price \\$100 and $a<b$</p>", "$a&lt;b$"),
    ("even_backslash_before_open_dd", r"<p>\\$$a<b$$</p>", r"\\$$a&lt;b$$"),
    ("even_backslash_before_close_dd", r"<p>$$a<b\\$$</p>", r"$$a&lt;b\\$$"),
    ("even_backslash_bracket", r"<p>\\\[a<b\\\]</p>", r"\\\[a&lt;b\\\]"),
    ("escaped_dd_inside_dd", r"<p>$$a<b\$$c<d$$</p>", r"$$a&lt;b\$$c&lt;d$$"),
    ("latex_linebreak_before_lt", r"<p>$$a \\<t$$</p>", r"$$a \\&lt;t$$"),
]

RULE1_SAFE_CASES = [
    ("spaced_lt", "<p>$a < b$</p>"),
    ("entity_lt", "<p>$a &lt; b$</p>"),
    ("latex_lt_cmd", "<p>$a \\lt b$</p>"),
    ("currency_to", "<p>Costs $5 to $10 today.</p>"),
    ("currency_or_per", "<p>Pay $5 or $10 per unit.</p>"),
    ("real_span_tag", "<span>$x$</span>"),
    ("inside_script", "<script>if (a<b && $x) {}</script>"),
    ("inside_pre", "<pre>$a<b$</pre>"),
    ("inside_code", "<code>$a<b$</code>"),
    ("inside_attr", '<div data-expr="$x<n$">ok</div>'),
    ("inside_comment", "<!-- $x<n$ -->"),
    ("inside_svg", "<svg><text>$a<b$</text></svg>"),
    ("inside_style", "<style>/* $a<b$ */</style>"),
    ("inside_textarea", "<textarea>$a<b$</textarea>"),
    ("paired_inline_html", "<p>$a <b>bold</b> c$</p>"),
    ("escaped_lt_char", r"<p>$\<t$</p>"),
    ("escaped_lt_in_display", r"<p>$$a \<t$$</p>"),
    ("latex_linebreak_then_bracket", r"<p>\\[a<b\\]</p>"),
]


@pytest.mark.parametrize(("name", "html", "expected_escaped"), RULE1_HAZARD_CASES)
def test_rule1_detects_and_escapes_katex_lt_hazards(
    name: str, html: str, expected_escaped: str
) -> None:
    hazards = find_katex_lt_hazards(html)
    assert hazards, f"Expected hazard for {name}"
    escaped = escape_katex_lt_in_html(html)
    assert expected_escaped in escaped
    assert find_katex_lt_hazards(escaped) == []


@pytest.mark.parametrize(("name", "html"), RULE1_SAFE_CASES)
def test_rule1_zero_false_positives_on_safe_cases(name: str, html: str) -> None:
    assert find_katex_lt_hazards(html) == [], f"Unexpected hazard for {name}"


# ── Rule 2: HTML/SVG structure & `#fig-id` cross-refs ────────────────────────


def test_rule2_catches_unclosed_dangling_self_closing_and_fig_refs() -> None:
    unclosed = "<!doctype html><html><body><figure><p>x</p></body></html>"
    errs = check_html_structure_and_refs(unclosed)
    assert any("<figure>: never closed; add </figure>" in e for e in errs)

    truncated = "<!doctype html><html><body><div>hi</div>"
    errs2 = check_html_structure_and_refs(truncated)
    assert any("<body>: never closed" in e for e in errs2)
    assert any("<html>: never closed" in e for e in errs2)

    dangling = "<!doctype html><html><body><p>ok</p></span></body></html>"
    assert any("</span>: closes nothing; remove it" in e for e in check_html_structure_and_refs(dangling))

    self_close = "<!doctype html><html><body><div/></body></html>"
    assert any("<div/>" in e for e in check_html_structure_and_refs(self_close))

    svg_self_close_ok = (
        '<!doctype html><html><body><svg viewBox="0 0 10 10"><path d="M0 0L5 5"/></svg></body></html>'
    )
    assert check_html_structure_and_refs(svg_self_close_ok) == []

    bad_ref = (
        '<!doctype html><html><body><figure id="fig-1"><figcaption><span class="fig-n"></span>A</figcaption></figure>'
        '<a href="#fig-2"></a></body></html>'
    )
    assert any('href="#fig-2" names no numbered <figure>' in e for e in check_html_structure_and_refs(bad_ref))

    unnumbered_fig = (
        '<!doctype html><html><body><figure id="fig-1"><figcaption>Plain</figcaption></figure>'
        '<a href="#fig-1">图</a></body></html>'
    )
    assert any('href="#fig-1" names no numbered <figure>' in e for e in check_html_structure_and_refs(unnumbered_fig))

    good_ref = (
        '<!doctype html><html><body><figure id="fig-1"><figcaption><span class="fig-n"></span>A</figcaption></figure>'
        '<a href="#fig-1"></a></body></html>'
    )
    assert check_html_structure_and_refs(good_ref) == []


# ── Rule 3: Standalone SVG vs HTML-embedded SVG legibility ───────────────────


def test_rule3_standalone_svg_vs_html_embedded_svg() -> None:
    no_fill_svg = '<svg viewBox="0 0 200 80"><title>T</title><desc>D</desc><text x="10" y="20">Hello</text></svg>'
    hard, _ = audit_svg_text_legibility(no_fill_svg, "svg")
    assert len(hard) == 1 and "standalone SVG strips <style>" in hard[0]

    styled_standalone = (
        '<svg viewBox="0 0 200 80"><title>T</title><desc>D</desc>'
        '<style>text{fill:var(--foreground)}</style><text x="10" y="20">Hello</text></svg>'
    )
    hard_styled, _ = audit_svg_text_legibility(styled_standalone, "svg")
    assert len(hard_styled) == 1

    bad_var_text = '<svg viewBox="0 0 200 80"><text x="10" y="20" fill="var(--text)">Hello</text></svg>'
    assert len(audit_svg_text_legibility(bad_var_text, "svg")[0]) == 1

    bad_fallback_var = '<svg viewBox="0 0 200 80"><text x="10" y="20" fill="var(--foreground, #111)">Hello</text></svg>'
    assert len(audit_svg_text_legibility(bad_fallback_var, "svg")[0]) == 1

    good_standalone = (
        '<svg viewBox="0 0 200 80"><text class="t" x="10" y="20">OK</text>'
        '<text fill="var(--foreground)" x="10" y="50">OK2</text></svg>'
    )
    assert audit_svg_text_legibility(good_standalone, "svg")[0] == []

    # HTML-embedded SVG allows <style>, Kit classes, and var(--text)
    good_html_svg = (
        '<!doctype html><html><head><style>.lbl{fill:var(--text)}</style></head><body>'
        '<svg viewBox="0 0 200 80"><g class="ve-n"><text x="10" y="20">Node</text></g>'
        '<text class="lbl" x="10" y="50">Styled</text></svg></body></html>'
    )
    assert audit_svg_text_legibility(good_html_svg, "html")[0] == []

    # Long text triggers soft warning only, never hard block
    long_svg = (
        '<svg viewBox="0 0 400 80"><text class="t" x="10" y="20">'
        "这是一段明显超过三十四个视觉列宽度的单行图注文字内容测试</text></svg>"
    )
    h_long, s_long = audit_svg_text_legibility(long_svg, "svg")
    assert h_long == []
    assert len(s_long) == 1 and "will not auto-wrap" in s_long[0]

    # @media dark-only rule must NOT count as unconditional light+dark safety
    dark_media_only = (
        '<!doctype html><html><head><style>@media (prefers-color-scheme: dark) { text { fill: #fff; } }</style></head>'
        '<body><svg viewBox="0 0 100 50"><text x="10" y="20">DarkOnly</text></svg></body></html>'
    )
    assert len(audit_svg_text_legibility(dark_media_only, "html")[0]) == 1

    nested_at_rule = (
        '<!doctype html><html><head><style>@media screen { @supports (display: grid) { text { fill: #fff; } } }</style></head>'
        '<body><svg viewBox="0 0 100 50"><text x="10" y="20">NestedOnly</text></svg></body></html>'
    )
    assert len(audit_svg_text_legibility(nested_at_rule, "html")[0]) == 1

    # Qualified selector `svg text.special` only grants safety to `.special`, not bare <text>
    qualified_sel = (
        '<!doctype html><html><head><style>svg text.special { fill: var(--text); }</style></head>'
        '<body><svg viewBox="0 0 100 50"><text x="10" y="20">Plain</text>'
        '<text class="special" x="10" y="40">Safe</text></svg></body></html>'
    )
    qual_hard, _ = audit_svg_text_legibility(qualified_sel, "html")
    assert len(qual_hard) == 1 and "Plain" in qual_hard[0]

    # Unwrapped long tail outside <tspan> triggers soft warning; whitespace between <tspan>s does not
    tail_outside_tspan = (
        '<svg viewBox="0 0 200 50"><text class="t" x="10" y="20">'
        "<tspan>ok</tspan> plus a very long tail outside tspan over thirty four chars</text></svg>"
    )
    h_tail, s_tail = audit_svg_text_legibility(tail_outside_tspan, "svg")
    assert h_tail == [] and len(s_tail) == 1

    clean_tspans = (
        '<svg viewBox="0 0 200 50"><text class="t" x="10" y="20">\n'
        '  <tspan x="10">short1</tspan>\n  <tspan x="10" dy="1.2em">short2</tspan>\n</text></svg>'
    )
    assert audit_svg_text_legibility(clean_tspans, "svg") == ([], [])


# ── Rule 4: Anti-Slop tiers & `.c-purple`/`.c-pink` exemption ─────────────────


def test_rule4_tier_separation_and_ramp_exemption() -> None:
    kit_cdn = '<!doctype html><html data-register="paper"><head><link href="https://fonts.googleapis.com/css2?family=Inter" rel="stylesheet"></head><body></body></html>'
    h1, _ = audit_anti_slop(kit_cdn, "html", attempt=2)
    assert len(h1) == 1  # Tier 1A never softens

    kit_eval = '<!doctype html><html data-register="paper"><body><script>eval("1+1")</script></body></html>'
    h_eval, _ = audit_anti_slop(kit_eval, "html", attempt=2)
    assert len(h_eval) == 1

    tier1b_html = (
        '<!doctype html><html data-register="paper"><head>'
        '<style>.card{backdrop-filter:blur(8px);font-family:Roboto;}body{min-height:100vh;text-align:center;}</style>'
        "</head><body><h1>🚀 01 Overview</h1></body></html>"
    )
    hard_a1, soft_a1 = audit_anti_slop(tier1b_html, "html", attempt=1)
    assert len(hard_a1) >= 3
    assert len(soft_a1) >= 2

    hard_a2, soft_a2 = audit_anti_slop(tier1b_html, "html", attempt=2)
    assert hard_a2 == []
    assert len(soft_a2) >= 5

    # .c-purple and .c-pink ramps are explicitly exempted
    ramp_html = (
        '<!doctype html><html data-register="paper"><head>'
        "<style>.c-purple{fill:#eeedfe;stroke:#534ab7;color:#3c3489;}.c-pink{fill:#fbeaf0;stroke:#993556;}</style>"
        "</head><body><p>ok</p></body></html>"
    )
    assert audit_anti_slop(ramp_html, "html", attempt=1)[0] == []


# ── Patch #1: `validate_and_audit_visualization` & `builtin.py` ──────────────


def test_patch1_single_pass_attempt2_repair_and_kit_opt_in_exemption(tmp_path: Path) -> None:
    registry = _registry(tmp_path)
    # Zero-JS Kit v2 HTML with <t hazard AND Tier 1B backdrop-filter
    kit_html = (
        '<!doctype html><html lang="zh-CN" data-register="paper"><head>'
        '<style>.box{backdrop-filter:blur(6px);}</style></head>'
        '<body><figure class="ve-steps" data-start="1"><div class="frame">'
        '<p data-s="1">满足 $0 <t < T$。</p></div><ol class="ve-cap"><li>第一步</li></ol>'
        "</figure></body></html>"
    )
    rep1 = validate_and_audit_visualization("html", kit_html, attempt=1, registry=registry)
    assert rep1.ok is False
    assert "will be parsed as an HTML tag" in rep1.error

    # Attempt 2 must NOT re-run Attempt 1 audit in builtin._text_validator!
    rep2 = validate_and_audit_visualization("html", kit_html, attempt=2, registry=registry)
    assert rep2.ok is True, rep2.error
    assert rep2.auto_repaired is True
    assert "$0 &lt;t < T$" in rep2.data
    assert any("backdrop-filter" in w for w in rep2.soft_warnings)

    # Classic HTML with Chinese reset button passes
    classic_zh = (
        '<!doctype html><html><head><meta name="viewport" content="width=device-width">'
        '</head><body><label>数值 <input></label><button id="rst">重置</button>'
        "<script>document.getElementById('rst').onclick=function(){};</script></body></html>"
    )
    rep_zh = validate_and_audit_visualization("html", classic_zh, attempt=1, registry=registry)
    assert rep_zh.ok is True, rep_zh.error

    # Plugin count stays 10 and html prompt stays concise (< 400 tokens)
    assert len(registry.catalog()) == len(registry.installed()) == 10
    html_plugin = registry.get("html")
    assert html_plugin is not None
    assert len(html_plugin.manifest.prompt.split()) < 320


# ── `tool.py` & `capability.py` single-turn repair loop ──────────────────────


@pytest.mark.asyncio
async def test_submit_tool_and_capability_single_turn_repair_tracking(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry = _registry(tmp_path)
    context = UnifiedContext(user_message="Visualize derivative")
    tool = SubmitVisualizationTool()

    bad_kit = (
        '<!doctype html><html lang="en" data-register="paper"><body>'
        '<figure class="ve-steps"><p data-s="1">$x<n$</p></figure></body></html>'
    )
    res1 = await tool.execute(
        _visualize_context=context,
        _visualizer_registry=registry,
        _requested_visualizer="html",
        visualizer="html",
        payload=bad_kit,
    )
    assert res1.success is False
    assert res1.metadata["attempt"] == 1
    assert "will be parsed as an HTML tag" in res1.content

    res2 = await tool.execute(
        _visualize_context=context,
        _visualizer_registry=registry,
        _requested_visualizer="html",
        visualizer="html",
        payload=bad_kit,
    )
    assert res2.success is True
    assert context.metadata["_visualizer_audit"]["attempts"] == 2
    assert context.metadata["_visualizer_audit"]["auto_repaired"] is True
    assert "$x&lt;n$" in context.metadata[VISUALIZATION_RESULT_KEY]["payload"]["data"]

    # Capability clears stale turn metadata on start and populates review.changed accurately
    class _FakeCleanPipeline:
        def __init__(self, **kwargs: Any) -> None:
            _ = kwargs
            self.usage = None

        async def run(self, ctx: UnifiedContext, _stream: StreamBus) -> dict[str, Any]:
            # Simulate clean Attempt 1 after prior dirty metadata was cleared at turn start.
            assert "_viz_repair_attempts" not in ctx.metadata
            assert "_visualizer_audit" not in ctx.metadata
            await SubmitVisualizationTool().execute(
                _visualize_context=ctx,
                _visualizer_registry=registry,
                _requested_visualizer="html",
                visualizer="html",
                payload=(
                    '<!doctype html><html lang="en" data-register="paper"><body>'
                    '<figure class="ve-steps"><p data-s="1">$x&lt;n$</p></figure></body></html>'
                ),
            )
            return {"completed": True, "rounds": 1}

    monkeypatch.setattr(chat_pipeline, "AgenticChatPipeline", _FakeCleanPipeline)
    monkeypatch.setattr(
        llm_config_module,
        "get_llm_config",
        lambda *args, **kwargs: SimpleNamespace(binding="openai", model="gpt-4o"),
    )

    cap_ctx = UnifiedContext(
        user_message="Visualize",
        active_capability="visualize",
        config_overrides={"render_mode": "html"},
        language="en",
        metadata={"_viz_repair_attempts": 99, "_visualizer_audit": {"attempts": 99}},
    )
    bus = StreamBus()
    events: list[StreamEvent] = []

    async def _collect() -> None:
        async for ev in bus.subscribe():
            events.append(ev)

    import asyncio

    consumer = asyncio.create_task(_collect())
    await asyncio.sleep(0)
    await VisualizeCapability().run(cap_ctx, bus)
    await asyncio.sleep(0)
    await bus.close()
    await consumer

    result_events = [
        ev for ev in events if ev.type == StreamEventType.RESULT
    ]
    assert result_events
    final_result = result_events[-1].metadata
    assert final_result["review"]["changed"] is False


# ── `build_fallback_html` XSS & token compliance ─────────────────────────────


def test_build_fallback_html_escapes_xss_and_uses_warm_paper_tokens() -> None:
    rendered = build_fallback_html(
        title='Title <script>alert("xss")</script>',
        summary='Body <img src=x onerror="alert(1)">\nLine 2',
        note="补充说明 <b>bold</b>",
    )
    assert "<script>alert" not in rendered
    assert "&lt;script&gt;alert(&quot;xss&quot;)&lt;/script&gt;" in rendered
    assert "&lt;img src=x onerror=&quot;alert(1)&quot;&gt;<br>Line 2" in rendered
    assert 'lang="zh-CN"' in rendered
    assert 'data-register="paper"' in rendered
    assert "Roboto" not in rendered
    assert "100vh" not in rendered
    assert "#F8FAFC" not in rendered
    assert "#1E40AF" not in rendered
    assert "#FEF3C7" not in rendered


# ── Tier B `visual_judge.py` unit tests (mocked VLM + budget) ────────────────


def test_visual_judge_fixtures_and_budget_guard(tmp_path: Path) -> None:
    main_cases = load_blind_cases("main")
    holdout_cases = load_blind_cases("holdout")
    assert len(main_cases) == 8
    assert len(holdout_cases) == 4
    assert any(c["subject"] == "biology" for c in main_cases)
    assert {c["id"] for c in main_cases}.isdisjoint({c["id"] for c in holdout_cases})

    ledger = tmp_path / "judge.sqlite3"
    budget = EvaluationBudget(ledger, DAILY_LIMIT)
    # 8 * 4096 * 24 = 786,432 << 2,000,000 DAILY_LIMIT
    res_id = reserve_visual_judge_budget(
        budget, image_count=8, text_prompt_tokens=600, output_limit=512, rate=24
    )
    assert res_id >= 1
    assert 8 * IMAGE_TOKEN_GUARD_RESERVE * 24 < DAILY_LIMIT


def test_visual_judge_blinding_tie_rule_and_mocked_vlm(tmp_path: Path) -> None:
    case = load_blind_cases("main")[0]
    a_views = [f"data:image/png;base64,AAAA{i}" for i in range(4)]
    b_views = [f"data:image/png;base64,BBBB{i}" for i in range(4)]

    s1, s2, mapping = permute_blind_pair(a_views, b_views, rng=random.Random(42))
    assert set(mapping.values()) == {"A", "B"}
    assert len(s1) == 4 and len(s2) == 4

    sys_p, msgs = build_blind_messages(case, s1, s2)
    serialized = sys_p + json.dumps(msgs)
    assert "<!doctype" not in serialized.lower()
    assert "<script" not in serialized.lower()
    assert "data-register=" not in serialized.lower()

    # Tie threshold: total diff == 1 and max_dim_diff == 1 -> tie
    tie_json = json.dumps(
        {
            "side_1": {"pictures": 4, "look": 4, "correct": 5, "specific": 4},
            "side_2": {"pictures": 4, "look": 3, "correct": 5, "specific": 4},
            "rationale": "Nearly equal.",
        }
    )
    tie_res = score_blind_verdict(tie_json, {"side_1": "A", "side_2": "B"})
    assert tie_res["winner"] == "tie"

    # Single dimension diff == 2 breaks tie even if total diff <= 1
    non_tie_json = json.dumps(
        {
            "side_1": {"pictures": 5, "look": 3, "correct": 4, "specific": 4},
            "side_2": {"pictures": 3, "look": 4, "correct": 4, "specific": 4},
            "rationale": "Side 1 has clearer visual diagrams.",
        }
    )
    win_res = score_blind_verdict(non_tie_json, {"side_1": "B", "side_2": "A"})
    assert win_res["winner"] == "B"

    class _FakeVisionClient:
        async def complete(self, _prompt: str, **_kwargs: Any) -> str:
            return json.dumps(
                {
                    "side_1": {"pictures": 5, "look": 5, "correct": 5, "specific": 4},
                    "side_2": {"pictures": 3, "look": 3, "correct": 4, "specific": 3},
                    "rationale": "Side 1 wins across diagrams and legibility.",
                }
            )

    import asyncio

    budget = EvaluationBudget(tmp_path / "blind.sqlite3", DAILY_LIMIT)
    verdict = asyncio.run(
        judge_blind_pair(
            case,
            a_views,
            b_views,
            budget=budget,
            client=_FakeVisionClient(),
            rng=random.Random(1),
        )
    )
    expected_winner = verdict["mapping"]["side_1"]
    assert verdict["winner"] == expected_winner
    assert verdict["upper_micro_usd"] > 0


def test_visual_judge_cli_dry_run_without_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import sys
    from deeptutor.eval import visual_judge

    ledger = tmp_path / "judge_cli.sqlite3"
    monkeypatch.setattr(
        sys,
        "argv",
        ["visual_judge", "--split", "main", "--dry-run", "--ledger", str(ledger)],
    )
    rc = visual_judge.main()
    assert rc == 0
    out = json.loads(capsys.readouterr().out.strip())
    assert out == {"split": "main", "cases": 8, "dry_run": True}


# ── Iteration 3 regression tests: HTML5 scanner, single-pass masker, CSS Rule 3 ──


def test_rule1_single_pass_ignores_comment_markers_inside_script_and_pre() -> None:
    script_comment = '<script>var a="<!--";</script><p>$x<n$</p><script>var b="-->";</script>'
    assert find_katex_lt_hazards(script_comment)
    assert escape_katex_lt_in_html(script_comment) == (
        '<script>var a="<!--";</script><p>$x&lt;n$</p><script>var b="-->";</script>'
    )

    pre_comment = "<pre><!--</pre><p>$x<n$</p><pre>--></pre>"
    assert find_katex_lt_hazards(pre_comment)
    assert escape_katex_lt_in_html(pre_comment) == "<pre><!--</pre><p>$x&lt;n$</p><pre>--></pre>"

    script_self_close_and_lt_attr = (
        '<script/>var a="$x<n$";</script><script data-x=1<2>var b="$y<m$";</script><p>$z<k$</p>'
    )
    escaped = escape_katex_lt_in_html(script_self_close_and_lt_attr)
    assert 'var a="$x<n$";' in escaped
    assert 'var b="$y<m$";' in escaped
    assert "<p>$z&lt;k$</p>" in escaped


def test_rule2_handles_unquoted_lt_attrs_and_non_void_raw_text_self_close() -> None:
    assert check_html_structure_and_refs("<!doctype html><html><body><div data-x=1<2></div></body></html>") == []

    # Outside <svg>/<math>, <script/> is non-void: flags <script/> without bogus </script> error
    # and without parsing HTML inside the script body.
    errs = check_html_structure_and_refs('<!doctype html><html><body><script/>var s="<div>";</script></body></html>')
    assert len(errs) == 1
    assert "<script/>: non-void HTML element cannot self-close" in errs[0]


def test_rule3_ignores_commented_style_non_text_selectors_not_and_hover() -> None:
    commented_style = (
        '<!doctype html><html><head><!-- <style>text { fill: var(--text); }</style> --></head>'
        '<body><svg viewBox="0 0 100 50"><text x="10" y="20">CommentedStyle</text></svg></body></html>'
    )
    assert len(audit_svg_text_legibility(commented_style, "html")[0]) == 1

    rect_class_only = (
        '<!doctype html><html><head><style>rect.foo { fill: #fff; }</style></head>'
        '<body><svg viewBox="0 0 100 50"><text class="foo" x="10" y="20">RectClassOnly</text></svg></body></html>'
    )
    assert len(audit_svg_text_legibility(rect_class_only, "html")[0]) == 1

    excluded_by_not = (
        '<!doctype html><html><head><style>svg text:not(.foo) { fill: var(--text); }</style></head>'
        '<body><svg viewBox="0 0 100 50"><text class="foo" x="10" y="20">ExcludedByNot</text></svg></body></html>'
    )
    assert len(audit_svg_text_legibility(excluded_by_not, "html")[0]) == 1

    hover_only = (
        '<!doctype html><html><head><style>svg text.foo:hover { fill: #fff; }</style></head>'
        '<body><svg viewBox="0 0 100 50"><text class="foo" x="10" y="20">HoverOnly</text></svg></body></html>'
    )
    assert len(audit_svg_text_legibility(hover_only, "html")[0]) == 1

    # Ancestor container class rule `g.node { fill: var(--text); }` covers descendant <text>, not bare <text class="node">
    group_rule = (
        '<!doctype html><html><head><style>g.node { fill: var(--text); }</style></head>'
        '<body><svg viewBox="0 0 100 50"><g class="node"><text x="10" y="20">InsideG</text></g>'
        '<text class="node" x="10" y="40">BareText</text></svg></body></html>'
    )
    g_hard, _ = audit_svg_text_legibility(group_rule, "html")
    assert len(g_hard) == 1 and "BareText" in g_hard[0]


# ── Iteration 4 regression tests: HTML5 abrupt & bang comment termination ──


@pytest.mark.parametrize("comment", ["<!-->", "<!--->", "<!-- --!>", "<!-- note --!>"])
def test_html5_abrupt_and_bang_comments_do_not_disable_rules_1_2_3_4(comment: str) -> None:
    # Rule 1: math after abrupt/bang comment is still detected and escaped
    rule1_html = f"{comment}<p>$x<n$</p>"
    assert find_katex_lt_hazards(rule1_html)
    assert escape_katex_lt_in_html(rule1_html) == f"{comment}<p>$x&lt;n$</p>"

    # Rule 2: unclosed <span> after abrupt/bang comment is still flagged
    rule2_html = f'{comment}<div id="a"><span>hi</div>'
    rule2_errs = check_html_structure_and_refs(rule2_html)
    assert any("<span>: never closed" in err for err in rule2_errs)

    # Rule 3: unstyled SVG <text> after abrupt/bang comment still emits hard error
    rule3_html = (
        f'<!doctype html><html><body>{comment}'
        '<svg viewBox="0 0 100 50"><text x="10" y="20">AbruptComment</text></svg>'
        "</body></html>"
    )
    rule3_hard, _ = audit_svg_text_legibility(rule3_html, "html")
    assert len(rule3_hard) == 1

    # Rule 4: Kit CDN script between abrupt/bang comment and later normal comment is still caught
    rule4_html = (
        f'<!doctype html><html data-register="paper"><body>{comment}'
        '<script src="https://cdn.jsdelivr.net/npm/x.js"></script><!-- trailing --></body></html>'
    )
    rule4_hard, _ = audit_anti_slop(rule4_html, "html", attempt=2)
    assert len(rule4_hard) == 1


def test_html5_bang_comment_wrapping_style_or_math_stays_masked() -> None:
    # A bang-terminated comment containing math or <style> must stay masked and not leak
    assert find_katex_lt_hazards("<!-- $x<n$ --!><p>ok</p>") == []
    bang_commented_style = (
        '<!doctype html><html><head><!-- <style>text { fill: var(--text); }</style> --!></head>'
        '<body><svg viewBox="0 0 100 50"><text x="10" y="20">BangCommentedStyle</text></svg></body></html>'
    )
    assert len(audit_svg_text_legibility(bang_commented_style, "html")[0]) == 1
