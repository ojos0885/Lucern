"""Wave B-Seal Track S-C Regression Gates (Gates 1 & 2):

1. Gate 1 — Full-Corpus KaTeX Zero-Crash Gate:
   Runs the exact production TypeScript/KaTeX pipeline (`InlineMathText` /
   `splitMathSegments` / `normalizeMathMarkup` / `normalizeChemProseAndMath` /
   `normalizeExtendedLatex` / `normalizeChemLatexInMath` + `katex.renderToString`
   with `throwOnError: true` and `mhchem`) across:
   - 100% of instantiated bank specs (`reg.get_sub_kc_bank_spec(..., seed=...)`
     + `_prepare_problem_spec` + `unseen_transfer` across 3,992 specs),
   - 100% of `subjects/*/units/*.json` (121 units),
   - 100% of `offline_packs/{whiteboard_frames,feynman,international_bilingual}`.
   Asserts 0 KaTeX parse errors, 0 `<span class=` HTML fragments, and 0 Japanese kana.

2. Gate 2 — International Course English Purity Gate:
   Iterates all 280 KCs across `ap_calc_bc`, `ap_phys_c`, `mit_linalg`, `mit_prob`,
   calls `compile_international_whiteboard_deck(kc_id)`, and asserts 0 CJK
   (`[\u4e00-\u9fff]`) and 0 `"符号"` leaks across all frames, headings, markdown,
   diagrams, quick checks, kit titles, and micro-charts (`FormulaAnatomyCardSpec`,
   `ContrastPairCardSpec`, `CausalDependencyTreeSpec`, etc.).
"""

from __future__ import annotations

import gzip
import json
from pathlib import Path
import re
import subprocess
import tempfile
from typing import Any

import deeptutor.learning.atlas as _atlas_pkg
from deeptutor.learning.atlas import get_atlas_registry, offline_tutor_store
from deeptutor.learning.whiteboard_compiler import (
    BoardMarkdownBlock,
    ConceptHeadingBlock,
    DiagramSvgBlock,
    KitLabBlock,
    MicroChartBlock,
    QuickCheckAnchorBlock,
    compile_international_whiteboard_deck,
    compile_whiteboard_deck,
)
from deeptutor.services.practice.step_scaffold_runtime import (
    _normalize_raw_transfer_entry,
    _prepare_problem_spec,
)
from tests.learning.test_bank_katex_and_kit_v2_delivery import _iter_spec_display_texts

_DT_SRC = Path(__file__).resolve().parents[2]
_WEB_ROOT = _DT_SRC / "web"
_ATLAS_ROOT = Path(_atlas_pkg.__file__).resolve().parent
_BANKS_ROOT = _ATLAS_ROOT / "banks"
_SUBJECTS_ROOT = _ATLAS_ROOT / "subjects"
_PACKS_ROOT = _ATLAS_ROOT / "offline_packs"

_SPAN_CLASS_RE = re.compile(r"<span\s+class\s*=", re.IGNORECASE)
_KANA_RE = re.compile(r"[\u3040-\u30ff]")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_TEMPLATE_VAR_RE = re.compile(r"(?<![\\{])\{[A-Za-z_][A-Za-z0-9_]*\}")

_MICRO_CHART_SKIP_KEYS = frozenset(
    {
        "id",
        "kind",
        "chart_type",
        "byrne_ref",
        "misconception_code",
        "semantic_tone",
        "tone",
        "orientation",
        "curve_id",
        "from",
        "from_id",
        "to",
        "path_group",
        "role",
        "source_id",
        "template_id",
        "scene_id",
    }
)

_NODE_KATEX_RUNNER = r"""
const fs = require("node:fs");
const Module = require("node:module");
const path = require("node:path");

const webRoot = process.argv[2];
const payloadPath = process.argv[3];
const ts = require(path.join(webRoot, "node_modules", "typescript"));
const React = require(path.join(webRoot, "node_modules", "react"));
const ReactDOMServer = require(path.join(webRoot, "node_modules", "react-dom", "server"));

const originalResolveFilename = Module._resolveFilename;
Module._resolveFilename = function (request, parent, isMain, options) {
  if (typeof request === "string") {
    if (request.startsWith("@/")) {
      const target = path.join(webRoot, request.slice(2));
      return originalResolveFilename.call(this, target, parent, isMain, options);
    }
    if (request.endsWith(".css")) {
      return request;
    }
  }
  return originalResolveFilename.call(this, request, parent, isMain, options);
};

require.extensions[".css"] = function (mod) {
  mod.exports = {};
};

function compileTs(mod, filename, isTsx) {
  const source = fs.readFileSync(filename, "utf8");
  const result = ts.transpileModule(source, {
    fileName: filename,
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      moduleResolution: ts.ModuleResolutionKind.Node10,
      target: ts.ScriptTarget.ES2020,
      jsx: isTsx ? ts.JsxEmit.ReactJSX : ts.JsxEmit.None,
      esModuleInterop: true,
      resolveJsonModule: true,
      allowSyntheticDefaultImports: true,
    },
  });
  mod._compile(result.outputText, filename);
}

require.extensions[".ts"] = (mod, filename) => compileTs(mod, filename, false);
require.extensions[".tsx"] = (mod, filename) => compileTs(mod, filename, true);

const katexConfig = require(path.join(webRoot, "lib", "katex-config.ts"));
const { InlineMathText } = require(path.join(webRoot, "shared", "ui", "InlineMathText.tsx"));
const { formatLatexForInline } = require(path.join(webRoot, "features", "whiteboard", "lib", "exportSvgAsset.ts"));
const { initI18n } = require(path.join(webRoot, "i18n", "init.ts"));

initI18n("zh");

let currentSource = "";
const strictErrors = [];
const origRenderToString = katexConfig.katex.renderToString.bind(katexConfig.katex);
katexConfig.katex.renderToString = function (tex, opts) {
  try {
    return origRenderToString(tex, { ...(opts || {}), throwOnError: true });
  } catch (err) {
    strictErrors.push({
      source: currentSource,
      tex: String(tex).slice(0, 240),
      error: err && err.message ? err.message : String(err),
    });
    return origRenderToString(tex, { ...(opts || {}), throwOnError: false });
  }
};

const items = JSON.parse(fs.readFileSync(payloadPath, "utf8"));
const htmlFailures = [];

for (const item of items) {
  currentSource = item.source;
  const textToRender =
    item.kind === "bare_tex"
      ? formatLatexForInline(item.text, Boolean(item.display))
      : item.text;
  if (!textToRender) continue;

  const html = ReactDOMServer.renderToStaticMarkup(
    React.createElement(InlineMathText, {
      text: textToRender,
      inlineDisplayMath: Boolean(item.inlineDisplayMath),
    }),
  );

  if (
    html.includes("katex-error") ||
    html.includes('mathcolor="#cc0000"') ||
    html.includes("color:#cc0000") ||
    html.includes("math-graceful-fallback") ||
    html.includes("math-error-rescue-card")
  ) {
    htmlFailures.push({
      source: item.source,
      text: item.text.slice(0, 240),
    });
  }
}

process.stdout.write(
  JSON.stringify({
    checked: items.length,
    strictErrorCount: strictErrors.length,
    strictErrors: strictErrors.slice(0, 25),
    htmlFailureCount: htmlFailures.length,
    htmlFailures: htmlFailures.slice(0, 25),
  }),
);
"""


def _read_jsonl_gz(path: Path) -> list[dict[str, Any]]:
    raw = gzip.decompress(path.read_bytes()).decode("utf-8")
    return [json.loads(line) for line in raw.splitlines() if line.strip()]


def _iter_strings_excluding(
    obj: Any,
    prefix: str,
    *,
    skip_keys: frozenset[str],
) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    if isinstance(obj, str):
        if obj.strip():
            out.append((prefix, obj))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            out.extend(_iter_strings_excluding(item, f"{prefix}[{idx}]", skip_keys=skip_keys))
    elif isinstance(obj, dict):
        for k, v in obj.items():
            ks = str(k)
            if ks in skip_keys:
                continue
            child = f"{prefix}.{ks}" if prefix else ks
            out.extend(_iter_strings_excluding(v, child, skip_keys=skip_keys))
    return out


def _collect_formula_anatomy_entries(
    fac: dict[str, Any],
    prefix: str,
) -> list[tuple[str, str, str]]:
    """Return `(source, kind, text)` for a FormulaAnatomyCard dict."""
    entries: list[tuple[str, str, str]] = []
    for fld in (
        "title_zh",
        "title_en",
        "intuition_one_liner_zh",
        "intuition_one_liner_en",
        "problem_it_solves_zh",
        "problem_it_solves_en",
        "prev_next_bridge_zh",
        "prev_next_bridge_en",
    ):
        val = str(fac.get(fld) or "").strip()
        if val:
            entries.append((f"{prefix}.{fld}", "inline", val))

    hero = str(fac.get("hero_formula_latex") or "").strip()
    if hero:
        entries.append((f"{prefix}.hero_formula_latex", "bare_tex_display", hero))

    for idx, sb in enumerate(fac.get("symbol_breakdowns") or ()):
        if not isinstance(sb, dict):
            continue
        sym = str(sb.get("symbol_latex") or sb.get("symbol") or "").strip()
        if sym:
            entries.append((f"{prefix}.symbol_breakdowns[{idx}].symbol_latex", "bare_tex", sym))
        for sf in ("role_label_zh", "role_label_en", "explanation_zh", "explanation_en", "meaning_zh"):
            sv = str(sb.get(sf) or "").strip()
            if sv:
                entries.append((f"{prefix}.symbol_breakdowns[{idx}].{sf}", "inline", sv))

    trap = fac.get("top_trap")
    if isinstance(trap, dict):
        for tf in ("trap_zh", "trap_en", "counterexample_zh", "counterexample_en"):
            tv = str(trap.get(tf) or "").strip()
            if tv:
                entries.append((f"{prefix}.top_trap.{tf}", "inline", tv))
    elif isinstance(trap, str) and trap.strip():
        entries.append((f"{prefix}.top_trap", "inline", trap.strip()))
    return entries


def test_full_corpus_katex_zero_crash_hygiene() -> None:
    """Gate 1: 0 KaTeX errors, 0 `<span class=` fragments, 0 Japanese kana across corpus."""
    reg = get_atlas_registry()

    bank_files = sorted(_BANKS_ROOT.glob("*/u*.json"))
    assert len(bank_files) == 121, f"Expected 121 bank unit files, found {len(bank_files)}"

    unit_files = sorted(_SUBJECTS_ROOT.glob("*/units/u*.json"))
    assert len(unit_files) == 121, f"Expected 121 subject unit files, found {len(unit_files)}"

    span_leaks: list[str] = []
    kana_leaks: list[str] = []
    dedup_items: dict[tuple[str, str, bool], dict[str, Any]] = {}

    def _record(source: str, text: str, *, kind: str = "inline", display: bool = False) -> None:
        if not text or not text.strip():
            return
        if _SPAN_CLASS_RE.search(text):
            span_leaks.append(f"{source}: {text[:160]!r}")
        if _KANA_RE.search(text):
            kana_leaks.append(f"{source}: {text[:160]!r}")
        key = (kind, text, display)
        if key not in dedup_items:
            dedup_items[key] = {
                "source": source,
                "kind": "bare_tex" if kind.startswith("bare_tex") else "inline",
                "display": display,
                "inlineDisplayMath": not display,
                "text": text,
            }

    # 1. All instantiated bank specs across 3,992 specs (seeds 0..2 + unseen_transfer)
    spec_count = 0
    for bf in bank_files:
        payload = json.loads(bf.read_text(encoding="utf-8"))
        subject_id = str(payload.get("subject_id") or bf.parent.name)
        for raw in payload.get("specs") or []:
            kid = str(raw.get("sub_kc_id") or raw.get("atlas_kc_id") or "").strip()
            assert kid, f"Missing sub_kc_id in {bf}"
            spec_count += 1

            for seed in range(3):
                inst = reg.get_sub_kc_bank_spec(kid, seed=seed)
                assert inst is not None, f"Failed to instantiate {kid} seed={seed}"
                prepared, _ = _prepare_problem_spec(inst, seed=seed)
                for fld, txt in _iter_spec_display_texts(prepared):
                    _record(f"bank:{kid}(seed={seed}).{fld}", txt)

            if isinstance(raw.get("unseen_transfer"), dict):
                ut = _normalize_raw_transfer_entry(
                    raw["unseen_transfer"], atlas_kc_id=kid, subject_id=subject_id
                )
                assert ut is not None, f"Failed unseen_transfer validation on {kid}"
                ut_prep, _ = _prepare_problem_spec(ut, seed=0)
                for fld, txt in _iter_spec_display_texts(ut_prep):
                    _record(f"bank:{kid}(unseen_transfer).{fld}", txt)

    assert spec_count >= 3992, f"Expected >= 3992 bank specs, scanned {spec_count}"

    # 2. All subjects/*/units/*.json (121 units)
    for uf in unit_files:
        unit_payload = json.loads(uf.read_text(encoding="utf-8"))
        sub_kcs = (
            unit_payload.get("sub_kcs") or unit_payload.get("kcs") or []
            if isinstance(unit_payload, dict)
            else unit_payload
        )
        for item in sub_kcs:
            if not isinstance(item, dict):
                continue
            kid = str(item.get("sub_kc_id") or item.get("atlas_kc_id") or uf.stem)
            name_zh = str(item.get("name_zh") or "").strip()
            if name_zh:
                _record(f"unit:{kid}.name_zh", name_zh)
            vb = item.get("visualizer_binding") or {}
            dp = vb.get("default_params") if isinstance(vb, dict) else None
            if isinstance(dp, dict):
                for dfld in ("title_zh", "subtitle_zh"):
                    dval = str(dp.get(dfld) or "").strip()
                    if dval:
                        _record(f"unit:{kid}.default_params.{dfld}", dval)

    # 3. offline_packs/whiteboard_frames (raw hygiene + compiled WhiteboardLessonDeck)
    wf_files = sorted((_PACKS_ROOT / "whiteboard_frames").glob("*.jsonl.gz"))
    assert wf_files, "Expected offline_packs/whiteboard_frames/*.jsonl.gz"
    for wf in wf_files:
        for idx, row in enumerate(_read_jsonl_gz(wf)):
            tid = str(row.get("topic_id") or f"{wf.stem}#{idx}")
            for src, val in _iter_strings_excluding(
                row, f"wf_raw:{tid}", skip_keys=_MICRO_CHART_SKIP_KEYS
            ):
                if _SPAN_CLASS_RE.search(val):
                    span_leaks.append(f"{src}: {val[:160]!r}")
                if _KANA_RE.search(val):
                    kana_leaks.append(f"{src}: {val[:160]!r}")
            sub_kc_ids = row.get("sub_kc_ids") or []
            rep_kid = str(sub_kc_ids[0]).strip() if sub_kc_ids else ""
            if rep_kid:
                deck = compile_whiteboard_deck(rep_kid)
                if deck is not None:
                    for fr in deck.frames:
                        _record(f"wf:{tid}({rep_kid}).{fr.frame_id}.keypoint", fr.keypoint_zh)
                        for blk in fr.blocks:
                            if isinstance(blk, ConceptHeadingBlock):
                                _record(f"wf:{tid}.{blk.id}.title", blk.title)
                                _record(f"wf:{tid}.{blk.id}.subtitle", blk.subtitle)
                            elif isinstance(blk, BoardMarkdownBlock):
                                _record(f"wf:{tid}.{blk.id}.markdown", blk.markdown)
                            elif isinstance(blk, DiagramSvgBlock):
                                _record(f"wf:{tid}.{blk.id}.caption", blk.caption)
                            elif isinstance(blk, QuickCheckAnchorBlock):
                                _record(f"wf:{tid}.{blk.id}.prompt", blk.prompt)
                            elif isinstance(blk, KitLabBlock):
                                _record(f"wf:{tid}.{blk.id}.title", blk.title)
                            elif isinstance(blk, MicroChartBlock):
                                _record(f"wf:{tid}.{blk.id}.title_zh", blk.title_zh)
                                _record(f"wf:{tid}.{blk.id}.subtitle_zh", blk.subtitle_zh)
                                spec_dump = blk.normalized_spec.model_dump(by_alias=True)
                                if spec_dump.get("kind") == "formula_anatomy_card":
                                    for src, knd, val in _collect_formula_anatomy_entries(
                                        spec_dump, f"wf:{tid}.{blk.id}.spec"
                                    ):
                                        _record(src, val, kind=knd, display=(knd == "bare_tex_display"))
                                else:
                                    for src, val in _iter_strings_excluding(
                                        spec_dump,
                                        f"wf:{tid}.{blk.id}.spec",
                                        skip_keys=_MICRO_CHART_SKIP_KEYS,
                                    ):
                                        _record(src, val)

    # 4. offline_packs/feynman
    feyn_files = sorted((_PACKS_ROOT / "feynman").glob("*.jsonl.gz"))
    assert feyn_files, "Expected offline_packs/feynman/*.jsonl.gz"
    for ff in feyn_files:
        for idx, row in enumerate(_read_jsonl_gz(ff)):
            kid = str(row.get("sub_kc_id") or f"{ff.stem}#{idx}")
            for fld in ("name_zh", "intuition_30s_zh", "why_invent_zh", "boundary_counterexample_zh"):
                val = str(row.get(fld) or "").strip()
                if val:
                    _record(f"feynman:{kid}.{fld}", val)
            for p_idx, pit in enumerate(row.get("top3_pitfalls_zh") or ()):
                if isinstance(pit, dict):
                    ps = str(pit.get("tip_zh") or pit.get("text") or "").strip()
                else:
                    ps = str(pit or "").strip()
                if ps:
                    _record(f"feynman:{kid}.top3_pitfalls_zh[{p_idx}]", ps)

    # 5. offline_packs/international_bilingual + compiled international decks
    intl_files = sorted((_PACKS_ROOT / "international_bilingual").glob("*.jsonl.gz"))
    assert intl_files, "Expected offline_packs/international_bilingual/*.jsonl.gz"
    for inf in intl_files:
        for idx, row in enumerate(_read_jsonl_gz(inf)):
            kid = str(row.get("kc_id") or f"{inf.stem}#{idx}")
            for fld in ("course_en", "unit_en", "kc_en", "kc_zh"):
                val = str(row.get(fld) or "").strip()
                if val:
                    _record(f"intl_raw:{kid}.{fld}", val)
            for f_idx, fr in enumerate(row.get("frames") or ()):
                if not isinstance(fr, dict):
                    continue
                for fld in ("keypoint_en", "keypoint_zh", "board_markdown_en", "board_markdown_zh"):
                    val = str(fr.get(fld) or "").strip()
                    if val:
                        _record(f"intl_raw:{kid}.frames[{f_idx}].{fld}", val)
                qc = fr.get("quick_check")
                if isinstance(qc, dict):
                    for qfld in (
                        "question_en",
                        "question_zh",
                        "praise_en",
                        "praise_zh",
                        "gentle_nudge_en",
                        "gentle_nudge_zh",
                    ):
                        qval = str(qc.get(qfld) or "").strip()
                        if qval:
                            _record(f"intl_raw:{kid}.frames[{f_idx}].qc.{qfld}", qval)
            fc = row.get("feynman_card")
            if isinstance(fc, dict):
                for src, val in _iter_strings_excluding(
                    fc, f"intl_raw:{kid}.feynman_card", skip_keys=_MICRO_CHART_SKIP_KEYS
                ):
                    _record(src, val)
            fac = row.get("formula_anatomy_card")
            if isinstance(fac, dict):
                for src, knd, val in _collect_formula_anatomy_entries(fac, f"intl_raw:{kid}.fac"):
                    _record(src, val, kind=knd, display=(knd == "bare_tex_display"))
            dmc = row.get("declarative_micro_chart")
            if isinstance(dmc, dict):
                for src, val in _iter_strings_excluding(
                    dmc, f"intl_raw:{kid}.dmc", skip_keys=_MICRO_CHART_SKIP_KEYS
                ):
                    _record(src, val)
            ft = row.get("followup_tree")
            if isinstance(ft, dict):
                for src, val in _iter_strings_excluding(
                    ft, f"intl_raw:{kid}.followup_tree", skip_keys=_MICRO_CHART_SKIP_KEYS
                ):
                    if not _TEMPLATE_VAR_RE.search(val):
                        _record(src, val)

    for course in offline_tutor_store.list_international_courses():
        cid = str(course["course_id"])
        for kc_meta in offline_tutor_store.get_international_kcs(cid):
            kid = str(kc_meta["kc_id"])
            deck = compile_international_whiteboard_deck(kid)
            assert deck is not None, f"Failed compile_international_whiteboard_deck({kid})"
            for fr in deck.frames:
                _record(f"intl_deck:{kid}.{fr.frame_id}.keypoint", fr.keypoint_zh)
                for blk in fr.blocks:
                    if isinstance(blk, ConceptHeadingBlock):
                        _record(f"intl_deck:{kid}.{blk.id}.title", blk.title)
                        _record(f"intl_deck:{kid}.{blk.id}.subtitle", blk.subtitle)
                    elif isinstance(blk, BoardMarkdownBlock):
                        _record(f"intl_deck:{kid}.{blk.id}.markdown", blk.markdown)
                    elif isinstance(blk, DiagramSvgBlock):
                        _record(f"intl_deck:{kid}.{blk.id}.caption", blk.caption)
                    elif isinstance(blk, QuickCheckAnchorBlock):
                        _record(f"intl_deck:{kid}.{blk.id}.prompt", blk.prompt)
                    elif isinstance(blk, KitLabBlock):
                        _record(f"intl_deck:{kid}.{blk.id}.title", blk.title)
                    elif isinstance(blk, MicroChartBlock):
                        _record(f"intl_deck:{kid}.{blk.id}.title_zh", blk.title_zh)
                        _record(f"intl_deck:{kid}.{blk.id}.subtitle_zh", blk.subtitle_zh)
                        spec_dump = blk.normalized_spec.model_dump(by_alias=True)
                        if spec_dump.get("kind") == "formula_anatomy_card":
                            for src, knd, val in _collect_formula_anatomy_entries(
                                spec_dump, f"intl_deck:{kid}.{blk.id}.spec"
                            ):
                                _record(src, val, kind=knd, display=(knd == "bare_tex_display"))
                        else:
                            for src, val in _iter_strings_excluding(
                                spec_dump,
                                f"intl_deck:{kid}.{blk.id}.spec",
                                skip_keys=_MICRO_CHART_SKIP_KEYS,
                            ):
                                _record(src, val)
                if fr.quick_check is not None:
                    qc = fr.quick_check
                    for fld in ("question_zh", "praise_zh", "gentle_nudge_zh"):
                        _record(f"intl_deck:{kid}.{fr.frame_id}.qc.{fld}", str(getattr(qc, fld) or ""))

    assert not span_leaks, f"HTML `<span class=` fragment leaks ({len(span_leaks)}): {span_leaks[:10]}"
    assert not kana_leaks, f"Japanese kana leaks ({len(kana_leaks)}): {kana_leaks[:10]}"

    payload_items = list(dedup_items.values())
    assert len(payload_items) > 10_000, f"Unexpectedly low deduplicated corpus size: {len(payload_items)}"

    with tempfile.TemporaryDirectory(prefix="lucern_katex_gate_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        runner_path = tmp_path / "katex_corpus_runner.cjs"
        payload_path = tmp_path / "corpus_strings.json"
        runner_path.write_text(_NODE_KATEX_RUNNER, encoding="utf-8")
        payload_path.write_text(json.dumps(payload_items, ensure_ascii=False), encoding="utf-8")

        proc = subprocess.run(
            ["node", str(runner_path), str(_WEB_ROOT), str(payload_path)],
            cwd=str(_WEB_ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        assert proc.returncode == 0, f"Node KaTeX runner crashed ({proc.returncode}):\n{proc.stderr}\n{proc.stdout}"
        report = json.loads(proc.stdout)

    assert report["strictErrorCount"] == 0, (
        f"KaTeX throwOnError=true parse failures ({report['strictErrorCount']}): "
        f"{report['strictErrors']}"
    )
    assert report["htmlFailureCount"] == 0, (
        f"InlineMathText rendered error/rescue cards ({report['htmlFailureCount']}): "
        f"{report['htmlFailures']}"
    )


def test_international_courses_english_purity_zero_cjk_and_fuhao() -> None:
    """Gate 2: All 280 international KCs compile with 0 CJK and 0 `"符号"` leaks."""
    courses = offline_tutor_store.list_international_courses()
    course_ids = {str(c["course_id"]) for c in courses}
    assert course_ids == {
        "intl_ap_calc_bc",
        "intl_ap_phys_c",
        "intl_mit_linalg",
        "intl_mit_prob",
    }, f"Unexpected international courses: {sorted(course_ids)}"

    violations: list[str] = []
    total_kcs = 0

    def _check_text(location: str, value: Any) -> None:
        if not isinstance(value, str) or not value:
            return
        if _CJK_RE.search(value) or "符号" in value:
            violations.append(f"{location}: {value[:160]!r}")

    def _check_block(location: str, blk: Any) -> None:
        if isinstance(blk, ConceptHeadingBlock):
            _check_text(f"{location}.title", blk.title)
            _check_text(f"{location}.subtitle", blk.subtitle)
        elif isinstance(blk, BoardMarkdownBlock):
            _check_text(f"{location}.markdown", blk.markdown)
        elif isinstance(blk, DiagramSvgBlock):
            _check_text(f"{location}.caption", blk.caption)
        elif isinstance(blk, QuickCheckAnchorBlock):
            _check_text(f"{location}.prompt", blk.prompt)
        elif isinstance(blk, KitLabBlock):
            _check_text(f"{location}.title", blk.title)
        elif isinstance(blk, MicroChartBlock):
            _check_text(f"{location}.title_zh", blk.title_zh)
            _check_text(f"{location}.subtitle_zh", blk.subtitle_zh)
            spec_dump = blk.normalized_spec.model_dump(by_alias=True)
            for path_str, val in _iter_strings_excluding(
                spec_dump,
                f"{location}.normalized_spec",
                skip_keys=_MICRO_CHART_SKIP_KEYS,
            ):
                _check_text(path_str, val)

    for cid in sorted(course_ids):
        kcs = offline_tutor_store.get_international_kcs(cid)
        assert len(kcs) > 0, f"No KCs for {cid}"
        for kc_meta in kcs:
            kid = str(kc_meta["kc_id"])
            total_kcs += 1
            deck = compile_international_whiteboard_deck(kid)
            assert deck is not None, f"compile_international_whiteboard_deck({kid}) returned None"

            _check_text(f"{kid}.feynman_intuition_zh", deck.feynman_intuition_zh)
            for q_idx, q in enumerate(deck.suggested_questions_zh):
                _check_text(f"{kid}.suggested_questions_zh[{q_idx}]", q)

            if deck.persistent_visual is not None:
                _check_block(f"{kid}.persistent_visual", deck.persistent_visual)

            for fr in deck.frames:
                f_loc = f"{kid}.{fr.frame_id}"
                _check_text(f"{f_loc}.keypoint_zh", fr.keypoint_zh)
                for blk in fr.blocks:
                    _check_block(f"{f_loc}.{blk.id}", blk)
                if fr.quick_check is not None:
                    qc = fr.quick_check
                    _check_text(f"{f_loc}.quick_check.question_zh", qc.question_zh)
                    _check_text(
                        f"{f_loc}.quick_check.expected_answer_canonical",
                        qc.expected_answer_canonical,
                    )
                    for v_idx, var in enumerate(qc.accepted_variants):
                        _check_text(f"{f_loc}.quick_check.accepted_variants[{v_idx}]", var)
                    _check_text(f"{f_loc}.quick_check.praise_zh", qc.praise_zh)
                    _check_text(f"{f_loc}.quick_check.gentle_nudge_zh", qc.gentle_nudge_zh)

    assert total_kcs == 280, f"Expected 280 international KCs, checked {total_kcs}"
    assert not violations, (
        f"International English purity leaks ({len(violations)}):\n" + "\n".join(violations[:25])
    )
