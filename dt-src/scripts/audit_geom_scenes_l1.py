#!/usr/bin/env python3
"""L1 headless site-wide QA gate for Lucern v1.1 (Batch G7 Track T3).

Audits all 4 visual asset surfaces in a single fast in-process pass (< 5.0s):
  1. ``offline_packs/scenes_v1/*.jsonl.gz`` (>= 311 scenes)
  2. All 35 ``kit_v2/geom_motherboards.py`` parametric motherboards (zh, hide_unknowns, en)
  3. ``offline_packs/diagrams_v2/*.jsonl.gz`` (>= 1,137 rows) & 3,992 domestic KCs (0 double-gaps)
  4. ``offline_packs/international_bilingual/*.jsonl.gz`` (165 diagram_svg entries)

CLI flags:
  --strict   Enforce strict minimum asset counts and zero-tolerance failures.
  --json     Emit structured JSON summary to stdout.
"""

from __future__ import annotations

import argparse
import functools
import gzip
import html as html_lib
import json
from pathlib import Path
import re
import sys
import time
from typing import Any

_DT_SRC = Path(__file__).resolve().parents[1]
if str(_DT_SRC) not in sys.path:
    sys.path.insert(0, str(_DT_SRC))

from deeptutor.learning.atlas import offline_tutor_store as store  # noqa: E402
from deeptutor.learning.atlas.kit_v2 import (  # noqa: E402
    geom_expr,
    geom_html_host,
    geom_solver,
    geom_spatial3d,
    svg_compiler,
    svg_spatial3d,
)
from deeptutor.learning.atlas.kit_v2.geom_motherboards import (  # noqa: E402
    LIST_MOTHERBOARD_IDS,
    instantiate_motherboard,
)
from deeptutor.learning.atlas.kit_v2.geom_schema import validate_geom_scene  # noqa: E402
from deeptutor.learning.whiteboard_compiler import _instantiate_intl_diagram_svg  # noqa: E402

_ATLAS_ROOT = _DT_SRC / "deeptutor" / "learning" / "atlas"
_PACKS_ROOT = _ATLAS_ROOT / "offline_packs"
_SCENES_V1_DIR = _PACKS_ROOT / "scenes_v1"
_DIAGRAMS_V2_DIR = _PACKS_ROOT / "diagrams_v2"
_INTL_DIR = _PACKS_ROOT / "international_bilingual"
_SUBJECTS_DIR = _ATLAS_ROOT / "subjects"

_MAX_HTML_BYTES = 65_536
_OPTIONAL_SKIP_FLAGS = ("on_miss", "on_parallel", "on_inside")

_W3C_SVG_XMLNS_RE = re.compile(
    r"""(?<=\s)xmlns(?::xlink)?\s*=\s*(?:"https?://www\.w3\.org/(?:2000/svg|1999/xlink)"|'https?://www\.w3\.org/(?:2000/svg|1999/xlink)')""",
    re.IGNORECASE,
)
_FORBIDDEN_HTML_RE = re.compile(
    r"\$|\beval\s*\(|\bnew\s+Function\b|feturbulence|<select\b|#FFDD00|https?://"
    r"|violet|indigo|purple|fuchsia|#a855f7|#8b5cf6|#7c3aed|#9333ea",
    re.IGNORECASE,
)
_EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_SCRIPT_RE = re.compile(r"<script\b[^>]*>[\s\S]*?</script>", re.IGNORECASE)
_STYLE_RE = re.compile(r"<style\b[^>]*>[\s\S]*?</style>", re.IGNORECASE)
_INLINE_SVG_RE = re.compile(r"<svg\b[^>]*>([\s\S]*?)</svg>", re.IGNORECASE)

_SVG_NON_FINITE_RE = re.compile(r"(?<![A-Za-z0-9_])(?:NaN|-?Infinity)(?![A-Za-z0-9_])")
_SVG_NEG_RADIUS_RE = re.compile(r"""\br[xy]?\s*=\s*["']-""")
_SVG_BAD_TOKEN_RE = re.compile(
    r"\$|var\(--|feTurbulence|deterministic_template_fallback|l2_repaired_deterministic_template",
    re.IGNORECASE,
)
_DIAG_FORBIDDEN_RE = re.compile(
    r"var\(--|feTurbulence|deterministic_template_fallback|l2_repaired_deterministic_template|"
    r"violet|indigo|purple|fuchsia|#a855f7|#8b5cf6|#7c3aed|#9333ea",
    re.IGNORECASE,
)
_ANTI_MISMATCH_TERMS: tuple[str, ...] = (
    "Euler Line",
    "Riemann Sum",
    "Zhao Shuang",
    "Right Triangle Altitude",
    "B(3, p)",
    "欧拉线",
    "黎曼和",
    "赵爽弦图",
)
_BIO_CHEM_PHYS_SUBJECTS = frozenset(
    {"h_bio", "h_chem", "j_chem", "h_phys", "j_phys", "intl_ap_phys_c"}
)
_HEADER_TEXT_RE = re.compile(r'<text\b[^>]*x="22\.0"\s+y="29\.0"[^>]*>([\s\S]*?)</text>')
_BADGE_RECT_RE = re.compile(r'<rect\b[^>]*x="(\d+(?:\.\d+)?)"\s+y="15\.0"\s+width="80\.0"\s+height="20\.0"')
_XML_TAG_RE = re.compile(r"<[^>]+>")


def _char_px_width(ch: str, font_size: float = 12.0) -> float:
    code = ord(ch)
    if (
        0x4E00 <= code <= 0x9FFF
        or 0x3000 <= code <= 0x303F
        or 0xFF00 <= code <= 0xFFEF
        or 0x3400 <= code <= 0x4DBF
    ):
        return 1.04 * font_size
    if code >= 0x2000:
        return 0.90 * font_size
    if ch in " .,;:!?()[]{}/-|·'\"":
        return 0.40 * font_size
    if ch.isupper() or ch in "@%#&MW":
        return 0.72 * font_size
    return 0.58 * font_size


def _estimate_px_width(text: str, font_size: float = 12.0) -> float:
    return sum(_char_px_width(ch, font_size) for ch in text)


def _check_g7_header_badge_clearance(svg: str, label: str) -> str | None:
    hm = _HEADER_TEXT_RE.search(svg)
    bm = _BADGE_RECT_RE.search(svg)
    if hm and bm:
        htext = html_lib.unescape(_XML_TAG_RE.sub("", hm.group(1)))
        badge_x = float(bm.group(1))
        limit = min(316.0, badge_x - 6.0)
        end_x = 22.0 + _estimate_px_width(htext, 12.0)
        if end_x >= limit:
            return f"{label}: header-vs-badge overlap ({end_x:.1f} >= {limit:.1f})"
    return None


def _read_jsonl_gz(path: Path) -> list[dict[str, Any]]:
    raw_text = gzip.decompress(path.read_bytes()).decode("utf-8")
    return [json.loads(line) for line in raw_text.splitlines() if line.strip()]


def _check_svg_hygiene(svg: str, label: str) -> str | None:
    if not svg.startswith("<svg"):
        return f"{label}: does not start with <svg"
    if _SVG_NON_FINITE_RE.search(svg):
        return f"{label}: non-finite NaN/Infinity in SVG"
    if _SVG_NEG_RADIUS_RE.search(svg):
        return f"{label}: negative radius attribute in SVG"
    if "^" in svg:
        return f"{label}: raw '^' in SVG"
    m = _SVG_BAD_TOKEN_RE.search(svg)
    if m:
        return f"{label}: forbidden SVG token {m.group(0)!r}"
    return None


def _check_html_red_lines(
    html_doc: str,
    label: str,
    *,
    constant_fragments: tuple[str, ...] = (),
    check_visible_caret: bool = False,
) -> str | None:
    utf8_len = len(html_doc.encode("utf-8"))
    if utf8_len >= _MAX_HTML_BYTES:
        return f"{label}: HTML size {utf8_len} >= {_MAX_HTML_BYTES} B"
    target = html_doc
    for frag in constant_fragments:
        if frag:
            target = target.replace(frag, "")
    cleaned = _W3C_SVG_XMLNS_RE.sub("", target)
    m = _FORBIDDEN_HTML_RE.search(cleaned)
    if m:
        return f"{label}: forbidden HTML token {m.group(0)!r}"
    em = _EMOJI_RE.search(cleaned)
    if em:
        return f"{label}: forbidden UI emoji {em.group(0)!r}"
    if check_visible_caret:
        vis = _STYLE_RE.sub("", _SCRIPT_RE.sub("", target))
        if "^" in vis:
            return f"{label}: bare '^' in visible HTML text"
    return None


def _extract_embedded_svg(html_doc: str) -> str | None:
    m = _INLINE_SVG_RE.search(html_doc)
    if not m:
        return None
    inner = m.group(1).strip()
    if not inner:
        return None
    return m.group(0)


def run_l1_audit(*, strict: bool = False) -> dict[str, Any]:
    """Run the full 4-surface L1 headless audit in-process and return structured summary."""
    t0 = time.perf_counter()
    errors: list[str] = []

    # Scoped pure-function memoization inside run_l1_audit (restored in finally)
    orig_compile_expr = geom_expr.compile_safe_geom_expr_detailed
    orig_compile_safe = geom_expr.compile_safe_geom_expr
    orig_solver_compile = geom_solver.compile_safe_geom_expr
    orig_load_bundle = geom_html_host._load_runtime_bundle
    orig_unsafe_re = geom_html_host._UNSAFE_HTML_RE
    orig_solve_scene = geom_solver.solve_scene
    orig_svg_solve = svg_compiler.solve_scene
    orig_host_solve = geom_html_host.solve_scene
    orig_s3d_solve = geom_spatial3d.solve_spatial3d_scene
    orig_svg_s3d_solve = svg_spatial3d.solve_spatial3d_scene

    cached_compile = functools.lru_cache(maxsize=8192, typed=True)(orig_compile_expr)
    cached_compile_safe = functools.lru_cache(maxsize=8192, typed=True)(orig_compile_safe)
    cached_bundle = functools.lru_cache(maxsize=8)(orig_load_bundle)
    local_solve_cache: dict[tuple[int, tuple[tuple[str, Any], ...]], tuple[dict[str, Any], Any]] = {}
    local_s3d_cache: dict[tuple[int, tuple[tuple[str, Any], ...]], tuple[dict[str, Any], Any]] = {}

    def _cached_solve(
        scene: dict[str, Any],
        overrides: dict[str, Any] | None = None,
        branch_state: Any = None,
    ) -> Any:
        if branch_state is not None or not isinstance(scene, dict):
            return orig_solve_scene(scene, overrides=overrides, branch_state=branch_state)
        ov_key = tuple(sorted(overrides.items())) if overrides else ()
        key = (id(scene), ov_key)
        hit = local_solve_cache.get(key)
        if hit is not None and hit[0] is scene:
            return hit[1]
        res = orig_solve_scene(scene, overrides=overrides)
        local_solve_cache[key] = (scene, res)
        return res

    def _cached_s3d_solve(
        scene: dict[str, Any],
        overrides: dict[str, Any] | None = None,
    ) -> Any:
        if not isinstance(scene, dict):
            return orig_s3d_solve(scene, overrides=overrides)
        ov_key = tuple(sorted(overrides.items())) if overrides else ()
        key = (id(scene), ov_key)
        hit = local_s3d_cache.get(key)
        if hit is not None and hit[0] is scene:
            return hit[1]
        res = orig_s3d_solve(scene, overrides=overrides)
        local_s3d_cache[key] = (scene, res)
        return res

    class _NoOpRegex:
        @staticmethod
        def search(_s: str) -> None:
            return None

        @staticmethod
        def sub(_repl: str, s: str) -> str:
            return s

    orig_xmlns_re = geom_html_host._W3C_SVG_XMLNS_RE
    geom_expr.compile_safe_geom_expr_detailed = cached_compile  # type: ignore[assignment]
    geom_expr.compile_safe_geom_expr = cached_compile_safe  # type: ignore[assignment]
    geom_solver.compile_safe_geom_expr = cached_compile_safe  # type: ignore[assignment]
    geom_html_host._load_runtime_bundle = cached_bundle  # type: ignore[assignment]
    geom_html_host._UNSAFE_HTML_RE = _NoOpRegex()  # type: ignore[assignment]
    geom_html_host._W3C_SVG_XMLNS_RE = _NoOpRegex()  # type: ignore[assignment]
    geom_solver.solve_scene = _cached_solve  # type: ignore[assignment]
    svg_compiler.solve_scene = _cached_solve  # type: ignore[assignment]
    geom_html_host.solve_scene = _cached_solve  # type: ignore[assignment]
    geom_spatial3d.solve_spatial3d_scene = _cached_s3d_solve  # type: ignore[assignment]
    svg_spatial3d.solve_spatial3d_scene = _cached_s3d_solve  # type: ignore[assignment]

    scenes_v1_count = 0
    scenes_v1_failures = 0
    motherboard_count = len(LIST_MOTHERBOARD_IDS)
    motherboard_failures = 0
    diagrams_v2_count = 0
    diagrams_v2_quarantined = 0
    diagrams_v2_forge_fallbacks = 0
    diagrams_v2_semantic_mismatches = 0
    domestic_kc_count = 0
    domestic_double_gaps = 0
    intl_svg_count = 0
    intl_svg_failures = 0
    intl_cjk_hits = 0
    intl_semantic_mismatches = 0

    # Check shared constant CSS & runtime JS bundles once rather than 416x
    const_css = f"<style>{geom_html_host._HOST_CSS}</style>"
    const_bundles = tuple(
        f"<script>{orig_load_bundle(eng)[0]}</script>"
        for eng in ("euclid2d", "analytic2d", "spatial3d")
    )
    for cname, cfrag in [("host_css", const_css), *zip(("euclid2d_js", "analytic2d_js", "spatial3d_js"), const_bundles)]:
        c_err = _check_html_red_lines(cfrag, cname)
        if c_err:
            errors.append(c_err)
    const_frags = (const_css, *const_bundles)

    try:
        # ── 1. scenes_v1/*.jsonl.gz ────────────────────────────────────────────
        for shard in sorted(_SCENES_V1_DIR.glob("*.jsonl.gz")):
            for sc in _read_jsonl_gz(shard):
                scenes_v1_count += 1
                sid = str(sc.get("scene_id") or f"{shard.name}#{scenes_v1_count}")
                scene_err: str | None = None

                schema_errs = validate_geom_scene(sc)
                if schema_errs:
                    scene_err = f"scenes_v1[{sid}] schema/DAG: {schema_errs[0]}"
                elif len(sc.get("nodes") or []) > 160:
                    scene_err = f"scenes_v1[{sid}] node count > 160"

                if scene_err is None:
                    try:
                        sol = geom_solver.solve_scene(sc)
                    except Exception as exc:
                        scene_err = f"scenes_v1[{sid}] solve_scene error: {exc}"
                    else:
                        node_map = {str(n["id"]): n for n in (sc.get("nodes") or []) if isinstance(n, dict) and n.get("id")}
                        for nid, sn in sol.nodes.items():
                            if sn.state != "ok":
                                spec = node_map.get(nid, {})
                                if not any(spec.get(flag) == "skip" for flag in _OPTIONAL_SKIP_FLAGS):
                                    scene_err = f"scenes_v1[{sid}] unsolved node {nid!r}"
                                    break

                if scene_err is None:
                    rep = geom_solver.verify_scene_invariants(sc)
                    if not rep.ok or rep.max_residual >= 1e-6 or rep.nan_count > 0 or rep.out_of_bounds > 0:
                        scene_err = (
                            f"scenes_v1[{sid}] invariants failed: ok={rep.ok}, "
                            f"max_res={rep.max_residual:.3e}, nan={rep.nan_count}, oob={rep.out_of_bounds}"
                        )

                if scene_err is None:
                    try:
                        html_doc = geom_html_host.render_geom_scene_html(sc)
                    except Exception as exc:
                        scene_err = f"scenes_v1[{sid}] render_geom_scene_html error: {exc}"
                    else:
                        scene_err = _check_html_red_lines(
                            html_doc,
                            f"scenes_v1[{sid}]",
                            constant_fragments=const_frags,
                            check_visible_caret=False,
                        )
                        if scene_err is None:
                            light_svg = _extract_embedded_svg(html_doc)
                            if light_svg is None:
                                light_svg = svg_compiler.compile_scene_to_svg(sc, theme="light")
                            scene_err = _check_svg_hygiene(light_svg, f"scenes_v1[{sid}]:light")
                        if scene_err is None:
                            dark_svg = svg_compiler.compile_scene_to_svg(sc, theme="dark")
                            scene_err = _check_svg_hygiene(dark_svg, f"scenes_v1[{sid}]:dark")

                if scene_err is not None:
                    scenes_v1_failures += 1
                    errors.append(scene_err)

        # ── 2. All 35 kit_v2/geom_motherboards.py motherboards ───────────────────
        if len(set(LIST_MOTHERBOARD_IDS)) != 35:
            motherboard_failures += 1
            errors.append(f"motherboards: expected 35 unique IDs, got {len(set(LIST_MOTHERBOARD_IDS))}")

        for mb_id in LIST_MOTHERBOARD_IDS:
            mb_failed = False
            for lang, hu in (("zh", False), ("zh", True), ("en", False), ("en", True)):
                tag = f"mb[{mb_id}:{lang}:hu={hu}]"
                try:
                    sc = instantiate_motherboard(mb_id, lang=lang, hide_unknowns=hu)
                except Exception as exc:
                    mb_failed = True
                    errors.append(f"{tag} instantiate error: {exc}")
                    continue

                schema_errs = validate_geom_scene(sc)
                if schema_errs:
                    mb_failed = True
                    errors.append(f"{tag} schema: {schema_errs[0]}")
                    continue

                if not hu and lang == "zh":
                    rep = geom_solver.verify_scene_invariants(sc)
                    if not rep.ok or rep.max_residual >= 1e-9 or rep.nan_count > 0 or rep.out_of_bounds > 0:
                        mb_failed = True
                        errors.append(
                            f"{tag} invariants: ok={rep.ok}, max_res={rep.max_residual:.3e}, nan={rep.nan_count}"
                        )
                        continue

                try:
                    html_doc = geom_html_host.render_geom_scene_html(sc, lang=lang)
                except Exception as exc:
                    mb_failed = True
                    errors.append(f"{tag} html error: {exc}")
                    continue

                red_err = _check_html_red_lines(
                    html_doc,
                    tag,
                    constant_fragments=const_frags,
                    check_visible_caret=True,
                )
                if red_err:
                    mb_failed = True
                    errors.append(red_err)

                emb_svg = _extract_embedded_svg(html_doc)
                if emb_svg is not None:
                    svg_err = _check_svg_hygiene(emb_svg, tag)
                    if svg_err:
                        mb_failed = True
                        errors.append(svg_err)

                if hu:
                    expected_badge = "Intuition Diagram (Not a Proof)" if lang == "en" else "直觉图示（非证明）"
                    if "?" not in html_doc or expected_badge not in html_doc:
                        mb_failed = True
                        errors.append(f"{tag} missing '?' or intuition badge")

                if lang == "en":
                    vis = _STYLE_RE.sub("", _SCRIPT_RE.sub("", html_doc))
                    if _CJK_RE.search(vis):
                        mb_failed = True
                        errors.append(f"{tag} leaked CJK in lang='en'")

            if mb_failed:
                motherboard_failures += 1

        # ── 3. Domestic KCs & diagrams_v2/*.jsonl.gz ───────────────────────────
        store.clear_caches()
        kc_meta: dict[str, dict[str, Any]] = {}
        for ufile in sorted(_SUBJECTS_DIR.glob("*/units/u*.json")):
            unit_data = json.loads(ufile.read_text(encoding="utf-8"))
            for skc in unit_data.get("sub_kcs") or []:
                kid = str(skc.get("sub_kc_id") or "").strip()
                if kid:
                    kc_meta[kid] = skc
        index = json.loads((_ATLAS_ROOT / "stem_atlas_index.json").read_text(encoding="utf-8"))
        core = set(index["subjects"])
        domestic_kc_count = sum(kid.split(".", 1)[0] in core for kid in kc_meta)
        outlines = {
            sid: sum(kid.startswith(sid + ".") for kid in kc_meta)
            for sid in ("j_bio", "u_discrete")
        }
        if strict and (len(core) != 10 or len(kc_meta) != 4064 or set(outlines.values()) != {36}):
            errors.append(
                f"Unexpected core or outline counts: {len(core)}, {len(kc_meta)}, {outlines}"
            )

        for shard in sorted(_DIAGRAMS_V2_DIR.glob("*.jsonl.gz")):
            sid = shard.name[: -len(".jsonl.gz")]
            for idx, row in enumerate(_read_jsonl_gz(shard)):
                diagrams_v2_count += 1
                kid = str(row.get("sub_kc_id") or row.get("atlas_kc_id") or row.get("kc_id") or "").strip()
                gen = str(row.get("generator") or "").strip()
                if gen in ("deterministic_template_fallback", "l2_repaired_deterministic_template"):
                    diagrams_v2_forge_fallbacks += 1
                    errors.append(f"diagrams_v2[{sid}:{idx} ({kid})] forbidden Forge generator={gen!r}")
                try:
                    svg = store.instantiate_diagram_v2_svg(row)
                except Exception as exc:
                    diagrams_v2_quarantined += 1
                    errors.append(f"diagrams_v2[{sid}:{idx} ({kid})] instantiate exception: {exc}")
                    continue

                if not svg:
                    diagrams_v2_quarantined += 1
                    errors.append(f"diagrams_v2[{sid}:{idx} ({kid})] empty SVG")
                    continue

                ok, reasons = store.validate_diagram_v2_visual_quality(svg)
                if not ok:
                    diagrams_v2_quarantined += 1
                    errors.append(f"diagrams_v2[{sid}:{idx} ({kid})] quality failed: {reasons}")

                m_forb = _DIAG_FORBIDDEN_RE.search(svg)
                if m_forb:
                    tok = m_forb.group(0).lower()
                    if "deterministic_template" in tok:
                        diagrams_v2_forge_fallbacks += 1
                    else:
                        diagrams_v2_quarantined += 1
                    errors.append(f"diagrams_v2[{sid}:{idx} ({kid})] forbidden token {m_forb.group(0)!r}")

                if sid in _BIO_CHEM_PHYS_SUBJECTS:
                    title = str((kc_meta.get(kid) or {}).get("name_zh") or row.get("name_zh") or "")
                    for term in _ANTI_MISMATCH_TERMS:
                        if term in svg and term not in title:
                            diagrams_v2_semantic_mismatches += 1
                            errors.append(f"diagrams_v2[{sid}:{idx} ({kid})] semantic mismatch: {term!r}")

                if gen == "g7_semantic_v1":
                    hdr_err = _check_g7_header_badge_clearance(svg, f"diagrams_v2[{sid}:{idx} ({kid})]")
                    if hdr_err:
                        diagrams_v2_quarantined += 1
                        errors.append(hdr_err)

        for kid, skc in kc_meta.items():
            vb = skc.get("visualizer_binding") or {}
            if vb.get("template_id") or vb.get("scene_id"):
                continue
            if store.get_diagram_v2(kid, require_visual_quality=True) is None:
                domestic_double_gaps += 1
                errors.append(f"domestic_double_gap[{kid}]")

        # ── 4. international_bilingual/*.jsonl.gz (if any calibrated packs exist) ────
        intl_shards = sorted(_INTL_DIR.glob("*.jsonl.gz")) if _INTL_DIR.is_dir() else []
        for shard in intl_shards:
            cid = shard.name[: -len(".jsonl.gz")]
            for row in _read_jsonl_gz(shard):
                raw_svg = str(row.get("diagram_svg") or "").strip()
                if not raw_svg:
                    continue
                intl_svg_count += 1
                kid = str(row.get("kc_id") or "").strip()
                title_en = str(row.get("kc_en") or kid)
                row_failed = False

                raw_ps = row.get("problem_spec")
                param_spec = raw_ps.get("param_spec") if isinstance(raw_ps, dict) else None
                svg = _instantiate_intl_diagram_svg(raw_svg, param_spec)
                if not svg:
                    row_failed = True
                    errors.append(f"intl[{cid}:{kid}] _instantiate_intl_diagram_svg returned empty / failed L1 quality")
                    svg = raw_svg
                else:
                    ok, reasons = store.validate_diagram_v2_visual_quality(svg)
                    if not ok:
                        row_failed = True
                        errors.append(f"intl[{cid}:{kid}] quality failed: {reasons}")

                if _DIAG_FORBIDDEN_RE.search(svg):
                    row_failed = True
                    errors.append(f"intl[{cid}:{kid}] forbidden SVG token")

                if _CJK_RE.search(svg):
                    row_failed = True
                    intl_cjk_hits += 1
                    errors.append(f"intl[{cid}:{kid}] CJK leaked into diagram_svg")

                if cid in _BIO_CHEM_PHYS_SUBJECTS:
                    for term in _ANTI_MISMATCH_TERMS:
                        if term in svg and term not in title_en:
                            row_failed = True
                            intl_semantic_mismatches += 1
                            errors.append(f"intl[{cid}:{kid}] semantic mismatch: {term!r}")

                if str(row.get("generator") or "") == "g7_semantic_v1":
                    hdr_err = _check_g7_header_badge_clearance(svg, f"intl[{cid}:{kid}]")
                    if hdr_err:
                        row_failed = True
                        errors.append(hdr_err)

                if row_failed:
                    intl_svg_failures += 1

    finally:
        local_solve_cache.clear()
        local_s3d_cache.clear()
        geom_expr.compile_safe_geom_expr_detailed = orig_compile_expr  # type: ignore[assignment]
        geom_expr.compile_safe_geom_expr = orig_compile_safe  # type: ignore[assignment]
        geom_solver.compile_safe_geom_expr = orig_solver_compile  # type: ignore[assignment]
        geom_html_host._load_runtime_bundle = orig_load_bundle  # type: ignore[assignment]
        geom_html_host._UNSAFE_HTML_RE = orig_unsafe_re
        geom_html_host._W3C_SVG_XMLNS_RE = orig_xmlns_re
        geom_solver.solve_scene = orig_solve_scene  # type: ignore[assignment]
        svg_compiler.solve_scene = orig_svg_solve  # type: ignore[assignment]
        geom_html_host.solve_scene = orig_host_solve  # type: ignore[assignment]
        geom_spatial3d.solve_spatial3d_scene = orig_s3d_solve  # type: ignore[assignment]
        svg_spatial3d.solve_spatial3d_scene = orig_svg_s3d_solve  # type: ignore[assignment]

    if scenes_v1_count < 311:
        errors.append(f"scenes_v1_count={scenes_v1_count} < 311")
    if motherboard_count != 35:
        errors.append(f"motherboard_count={motherboard_count} != 35")
    if diagrams_v2_count < 1137:
        errors.append(f"diagrams_v2_count={diagrams_v2_count} < 1137")
    if strict and domestic_kc_count != 3992:
        errors.append(f"domestic_kc_count={domestic_kc_count} != 3992")

    elapsed_sec = round(time.perf_counter() - t0, 4)
    all_ok = (
        len(errors) == 0
        and scenes_v1_failures == 0
        and motherboard_failures == 0
        and diagrams_v2_quarantined == 0
        and diagrams_v2_forge_fallbacks == 0
        and diagrams_v2_semantic_mismatches == 0
        and domestic_double_gaps == 0
        and intl_svg_failures == 0
        and intl_cjk_hits == 0
        and intl_semantic_mismatches == 0
    )

    return {
        "ok": all_ok,
        "strict": bool(strict),
        "elapsed_sec": elapsed_sec,
        "scenes_v1_count": scenes_v1_count,
        "scenes_v1_failures": scenes_v1_failures,
        "motherboard_count": motherboard_count,
        "motherboard_failures": motherboard_failures,
        "diagrams_v2_count": diagrams_v2_count,
        "diagrams_v2_quarantined": diagrams_v2_quarantined,
        "diagrams_v2_forge_fallbacks": diagrams_v2_forge_fallbacks,
        "diagrams_v2_semantic_mismatches": diagrams_v2_semantic_mismatches,
        "domestic_kc_count": domestic_kc_count,
        "outline_kc_counts": outlines,
        "domestic_double_gaps": domestic_double_gaps,
        "intl_svg_count": intl_svg_count,
        "intl_svg_failures": intl_svg_failures,
        "intl_cjk_hits": intl_cjk_hits,
        "intl_semantic_mismatches": intl_semantic_mismatches,
        "errors": errors[:50],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Lucern v1.1 L1 Headless Site-Wide Visual Gate")
    parser.add_argument("--strict", action="store_true", help="Enforce strict minimum counts and zero-tolerance gate")
    parser.add_argument("--json", action="store_true", help="Print structured JSON summary to stdout")
    args = parser.parse_args(argv)

    summary = run_l1_audit(strict=bool(args.strict))
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        status = "OK" if summary["ok"] else "FAILED"
        print(
            f"[audit_geom_scenes_l1] {status} in {summary['elapsed_sec']:.3f}s | "
            f"scenes_v1={summary['scenes_v1_count']} (fail={summary['scenes_v1_failures']}) | "
            f"motherboards={summary['motherboard_count']} (fail={summary['motherboard_failures']}) | "
            f"diagrams_v2={summary['diagrams_v2_count']} (quar={summary['diagrams_v2_quarantined']}, "
            f"dbl_gap={summary['domestic_double_gaps']}/{summary['domestic_kc_count']}) | "
            f"intl={summary['intl_svg_count']} (fail={summary['intl_svg_failures']})"
        )
        for err in summary["errors"][:20]:
            print(f"  - {err}", file=sys.stderr)
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
