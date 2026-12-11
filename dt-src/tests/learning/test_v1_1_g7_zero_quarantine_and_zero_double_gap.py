"""Tests for Wave 5 Batch G7 Track T2: zero quarantine, zero domestic double-gaps, and 165/165 international SVGs."""

from __future__ import annotations

import gzip
import html
import json
from pathlib import Path
import re
import subprocess
import sys

from deeptutor.learning.atlas import offline_tutor_store as store
from deeptutor.learning.whiteboard_compiler import compile_international_whiteboard_deck

if str(Path(__file__).resolve().parents[3] / "dt-src" / "scripts") not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "dt-src" / "scripts"))
import generate_g7_semantic_diagrams as _gen_g7  # noqa: E402

_REPO_ROOT = Path(__file__).resolve().parents[3]
_DT_SRC = _REPO_ROOT / "dt-src"
_PACKS_ROOT = _DT_SRC / "deeptutor" / "learning" / "atlas" / "offline_packs"
_SUBJECTS_DIR = _DT_SRC / "deeptutor" / "learning" / "atlas" / "subjects"
_SCRIPTS_DIR = _DT_SRC / "scripts"
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_FORBIDDEN_RE = re.compile(
    r"var\(--|feTurbulence|deterministic_template_fallback|l2_repaired_deterministic_template|"
    r"violet|indigo|purple|fuchsia|#a855f7|#8b5cf6",
    re.IGNORECASE,
)
_ANTI_MISMATCH_TERMS = (
    "Euler Line",
    "Riemann Sum",
    "Zhao Shuang",
    "Right Triangle Altitude",
    "B(3, p)",
    "欧拉线",
    "黎曼和",
    "赵爽弦图",
)


def _load_all_domestic_kcs() -> dict[str, dict]:
    kcs: dict[str, dict] = {}
    for ufile in sorted(_SUBJECTS_DIR.glob("*/units/u*.json")):
        data = json.loads(ufile.read_text(encoding="utf-8"))
        for skc in data.get("sub_kcs") or []:
            kid = str(skc.get("sub_kc_id") or "").strip()
            if kid:
                kcs[kid] = skc
    return kcs


def test_diagrams_v2_zero_quarantine_zero_forge_fallback_and_layer_a_zhao() -> None:
    store.clear_caches()
    kc_meta = _load_all_domestic_kcs()
    shards = sorted((_PACKS_ROOT / "diagrams_v2").glob("*.jsonl.gz"))
    assert len(shards) == 10

    total_rows = 0
    g7_rows = 0
    legacy_no_warm_paper = 0
    g7_double_gap_rows = 0
    seen_kcs: set[str] = set()
    zhao_tiers: list[str] = []
    rep_svgs: dict[str, tuple[str, str]] = {}

    for shard in shards:
        sid = shard.name[: -len(".jsonl.gz")]
        with gzip.open(shard, "rt", encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                row = json.loads(line)
                total_rows += 1
                kid = str(row.get("sub_kc_id") or row.get("atlas_kc_id") or "").strip()
                seen_kcs.add(kid)
                svg = store.instantiate_diagram_v2_svg(row)
                assert svg
                ok, reasons = store.validate_diagram_v2_visual_quality(svg)
                assert ok, f"{kid} failed L1 quality: {reasons}"
                assert not _FORBIDDEN_RE.search(svg), f"{kid} hit forbidden SVG token"
                tier = str(row.get("visual_tier") or "")
                svg_low = svg.lower()
                has_warm_paper = (
                    ("#f7f5f0" in svg_low)
                    if tier == "scene_v1_compiled"
                    else ("#faf8f5" in svg_low or "#f3efe8" in svg_low)
                )
                if row.get("generator") != "g7_semantic_v1" or not has_warm_paper:
                    legacy_no_warm_paper += 1
                assert row.get("generator") == "g7_semantic_v1", f"{kid} still legacy: {row.get('generator')}"
                assert tier in {"scene_v1_compiled", "semantic_blueprint"}, f"{kid} unexpected tier={tier}"
                assert has_warm_paper, f"{kid} missing warm-paper background (tier={tier})"
                g7_rows += 1
                assert "$" not in re.sub(r"<style\b[^>]*>[\s\S]*?</style>", "", svg, flags=re.IGNORECASE)
                title = str((kc_meta.get(kid) or {}).get("name_zh") or row.get("name_zh") or kid)
                inv = _gen_g7._check_svg_invariants(
                    svg, subject_id=sid, title=title, lang="zh", visual_tier=tier
                )
                assert not inv, f"{kid} failed G7-Seal invariants: {inv}"
                if tier == "semantic_blueprint":
                    m_vb = re.search(r'viewBox="([^"]+)"', svg, flags=re.IGNORECASE)
                    assert m_vb is not None, f"{kid} missing viewBox"
                    vb_parts = [float(p) for p in re.split(r"[\s,]+", m_vb.group(1).strip()) if p]
                    vw, vh = vb_parts[2], vb_parts[3]
                    for tm in _gen_g7._TEXT_EL_RE.finditer(svg):
                        attrs = {
                            am.group(1).lower(): (am.group(2) if am.group(2) is not None else am.group(3))
                            for am in _gen_g7._XML_ATTR_RE.finditer(tm.group(1) or "")
                        }
                        txt = html.unescape(re.sub(r"<[^>]+>", "", tm.group(2) or "").strip())
                        if not txt:
                            continue
                        tx = float(attrs.get("x", "0"))
                        ty = float(attrs.get("y", "0"))
                        tsize = float(attrs.get("font-size", "11"))
                        anchor = attrs.get("text-anchor", "start")
                        tw = _gen_g7._estimate_px_width(txt, tsize)
                        if anchor == "middle":
                            left, right = tx - tw / 2.0, tx + tw / 2.0
                        elif anchor == "end":
                            left, right = tx - tw, tx
                        else:
                            left, right = tx, tx + tw
                        assert left >= 12.0, f"{kid} text left clipped ({left:.1f} < 12): {txt}"
                        assert right <= vw - 12.0, f"{kid} text right clipped ({right:.1f} > {vw - 12.0}): {txt}"
                        assert 16.0 <= ty <= vh - 10.0, f"{kid} text vert clipped ({ty:.1f}): {txt}"
                if str(row.get("target_id") or "").startswith("g7_semantic::"):
                    g7_double_gap_rows += 1
                if sid in {"h_bio", "h_chem", "j_chem", "h_phys", "j_phys"}:
                    for term in _ANTI_MISMATCH_TERMS:
                        if term not in title:
                            assert term not in svg, f"{kid} anti-mismatch leak: {term}"
                if kid == "j_math.u08.t09.s1" and tier:
                    zhao_tiers.append(tier)
                if kid in {
                    "h_math.u05.t06.s1",
                    "h_math.u07.t03.s1",
                    "j_math.u12.t10.s3",
                    "j_math.u14.t08.s2",
                    "h_math.u11.t04.s1",
                    "h_math.u11.t04.s3",
                    "h_math.u11.t05.s1",
                    "h_chem.u02.t05.s2",
                }:
                    rep_svgs[kid] = (tier, svg)

    assert total_rows >= 1137
    assert g7_rows == total_rows
    assert legacy_no_warm_paper == 0
    assert len(seen_kcs) >= 1014
    assert g7_double_gap_rows == 130
    assert "scene_v1_compiled" in zhao_tiers
    zhao_rec = store.get_diagram_v2("j_math.u08.t09.s1", require_visual_quality=True)
    assert zhao_rec is not None

    # 4 representative diagram families spot-checks
    assert "h_math.u05.t06.s1" in rep_svgs and rep_svgs["h_math.u05.t06.s1"][0] == "scene_v1_compiled"
    assert "j_math.u12.t10.s3" in rep_svgs and "弧长 2πr" in rep_svgs["j_math.u12.t10.s3"][1]
    assert "j_math.u14.t08.s2" in rep_svgs and "侧面积 = 2πr × h" in rep_svgs["j_math.u14.t08.s2"][1]
    assert "h_math.u11.t04.s3" in rep_svgs and "渐近线 y=±(b/a)x" in rep_svgs["h_math.u11.t04.s3"][1]
    assert "h_math.u11.t05.s1" in rep_svgs and "|PF| = d" in rep_svgs["h_math.u11.t05.s1"][1]
    assert "h_chem.u02.t05.s2" in rep_svgs
    chem_svg = rep_svgs["h_chem.u02.t05.s2"][1]
    for stage_lbl in ("饱和食盐水除 HCl", "浓硫酸干燥", "NaOH 尾气吸收"):
        assert stage_lbl in chem_svg


def test_domestic_3992_kcs_zero_double_gaps() -> None:
    store.clear_caches()
    kc_meta = _load_all_domestic_kcs()
    assert len(kc_meta) == 3992

    interactive = 0
    diag_only = 0
    double_gaps: list[str] = []
    for kid, skc in kc_meta.items():
        vb = skc.get("visualizer_binding") or {}
        has_interactive = bool(vb.get("template_id") or vb.get("scene_id"))
        has_diag = store.get_diagram_v2(kid, require_visual_quality=True) is not None
        if has_interactive:
            interactive += 1
        elif has_diag:
            diag_only += 1
        else:
            double_gaps.append(kid)

    assert interactive >= 3859
    assert diag_only >= 133
    assert double_gaps == [], f"Remaining double gaps: {double_gaps[:10]}"


def test_international_165_of_165_svgs_pass_l1_and_zero_cjk() -> None:
    store.clear_caches()
    shards = sorted((_PACKS_ROOT / "international_bilingual").glob("*.jsonl.gz"))
    assert len(shards) == 4

    total_svg = 0
    for shard in shards:
        cid = shard.name[: -len(".jsonl.gz")]
        with gzip.open(shard, "rt", encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                row = json.loads(line)
                raw_svg = str(row.get("diagram_svg") or "").strip()
                if not raw_svg:
                    continue
                total_svg += 1
                kid = str(row.get("kc_id") or "").strip()
                title_en = str(row.get("kc_en") or kid)
                deck = compile_international_whiteboard_deck(kid)
                assert deck is not None
                diags = [b for fr in deck.frames for b in fr.blocks if b.kind == "diagram_svg"]
                assert len(diags) >= 1, f"{kid} emitted no diagram_svg"
                rendered = diags[0].svg
                ok, reasons = store.validate_diagram_v2_visual_quality(rendered)
                assert ok, f"{kid} failed L1: {reasons}"
                assert not _CJK_RE.search(rendered), f"{kid} leaked CJK into international SVG"
                assert not _FORBIDDEN_RE.search(rendered)
                assert not re.search(r'(?:width|height|r|rx|ry)\s*=\s*["\']-', rendered)
                if cid == "intl_ap_phys_c":
                    for term in _ANTI_MISMATCH_TERMS:
                        if term not in title_en:
                            assert term not in rendered, f"{kid} anti-mismatch leak: {term}"

    assert total_svg == 165


def test_generate_g7_semantic_diagrams_verify_only_and_manifest_merkle() -> None:
    if str(_SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(_SCRIPTS_DIR))
    import sync_cloud_assets  # noqa: E402

    manifest = json.loads((_PACKS_ROOT / "asset_sync_manifest.json").read_text(encoding="utf-8"))
    by_id = {e["asset_id"]: e for e in manifest["entries"]}
    for aid, subdir in (
        ("s2d_a1_diagrams_v2", "diagrams_v2"),
        ("s2d_b_international_bilingual", "international_bilingual"),
    ):
        sha, sz, cnt = sync_cloud_assets._directory_merkle_sha256(_PACKS_ROOT / subdir)
        assert by_id[aid]["file_sha256"] == sha
        assert by_id[aid]["size_bytes"] == sz
        assert by_id[aid]["record_count"] == cnt

    script = _SCRIPTS_DIR / "generate_g7_semantic_diagrams.py"
    proc = subprocess.run(
        [sys.executable, "-B", str(script), "--verify-only"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"--verify-only failed:\n{proc.stdout}\n{proc.stderr}"
    assert "legacy_no_warm_paper=0" in proc.stdout
