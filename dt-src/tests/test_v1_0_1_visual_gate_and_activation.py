"""Track 2 v1.0.1 tests: visual quality gate, kit_lab priority, enrichment/intl/audio routes & practice wiring."""

from __future__ import annotations

import ast
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.contracts.responses.mastery import (
    InternationalCatalogResponse,
    MasteryBridgeEnrichmentResponse,
    MasteryKpEnrichmentResponse,
    MasteryUnitEnrichmentResponse,
    StepScaffoldSessionResponse,
    WhiteboardLessonDeckResponse,
)
from deeptutor.api.module_routes import mount_module_routes
from deeptutor.api.router_loader import RouterLoader
from deeptutor.api.routers.learning.mastery_enrichment_routes import router as enrichment_router
from deeptutor.learning import whiteboard_compiler
from deeptutor.learning.atlas import offline_tutor_store as store
from deeptutor.services.practice.step_scaffold_runtime import StepScaffoldRuntime


def test_diagram_v2_visual_quality_gate_and_zhao_shuang_repair() -> None:
    # The former drawing was an open U with duplicate parallel lines. Keep
    # the rejection fixture even though the current dissection is repaired.
    old = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
        '<polyline points="10,10 10,80 90,80 90,10"/>'
        '<line x1="10" x2="90" y1="40" y2="40"/>'
        '<line x1="10" x2="90" y1="42" y2="42"/>'
        '<line x1="10" x2="90" y1="75" y2="75"/></svg>'
    )
    ok, reasons = store.validate_diagram_v2_visual_quality(old)
    assert not ok and "no_closed_shape" in reasons
    repaired = store.get_diagram_v2("j_math.u08.t09.s1", require_visual_quality=True)
    assert repaired is not None
    assert store.validate_diagram_v2_visual_quality(repaired["rendered_svg"]) == (True, [])
    assert all(f">{label}<" in repaired["rendered_svg"] for label in "ABCDEFGH")

    # Valid diagram passes
    good = store.get_diagram_v2("h_math.u02.t08.s1", require_visual_quality=True)
    assert good is not None and "<svg" in good["rendered_svg"].lower()

    # Deterministic rejection rules
    assert store.validate_diagram_v2_visual_quality("<svg><g></svg>")[0] is False
    assert "xss_pattern" in store.validate_diagram_v2_visual_quality(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><script>alert(1)</script><circle cx="10" cy="10" r="5"/><circle cx="20" cy="20" r="5"/><circle cx="30" cy="30" r="5"/><circle cx="40" cy="40" r="5"/></svg>'
    )[1]
    assert "css_var_present" in store.validate_diagram_v2_visual_quality(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><circle cx="10" cy="10" r="5" stroke="var(--fg)"/><circle cx="20" cy="20" r="5"/><circle cx="30" cy="30" r="5"/><circle cx="40" cy="40" r="5"/></svg>'
    )[1]
    assert "uninterpolated_placeholder" in store.validate_diagram_v2_visual_quality(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><circle cx="10" cy="10" r="5"/><circle cx="20" cy="20" r="5"/><circle cx="30" cy="30" r="5"/><circle cx="40" cy="40" r="5"/><text x="10" y="20">{missing}</text></svg>'
    )[1]
    assert "text_collision" in store.validate_diagram_v2_visual_quality(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><circle cx="10" cy="10" r="5"/><circle cx="20" cy="20" r="5"/><circle cx="30" cy="30" r="5"/><circle cx="40" cy="40" r="5"/><text x="50" y="50">A</text><text x="55" y="53">B</text></svg>'
    )[1]


def test_whiteboard_kit_lab_priority_and_headless_ast() -> None:
    wb_tree = ast.parse(Path(whiteboard_compiler.__file__).read_text(encoding="utf-8"))
    for node in ast.walk(wb_tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith(("deeptutor.api", "fastapi", "electron"))
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert not node.module.startswith(("deeptutor.api", "fastapi", "electron"))

    deck = whiteboard_compiler.compile_whiteboard_deck("j_math.u08.t09.s1", path_id="p_kit")
    blocks = [b for f in deck.frames for b in f.blocks]
    kit_blocks = [b for b in blocks if b.kind == "kit_lab"]
    diag_blocks = [b for b in blocks if b.kind == "diagram_svg"]
    assert len(kit_blocks) == 1
    assert kit_blocks[0].template_id == "math_geom_svg_v1"
    assert kit_blocks[0].html.strip()
    assert "$" not in kit_blocks[0].html
    assert not diag_blocks


def test_enrich_whiteboard_deck_audio_and_endpoints(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    forge_root = tmp_path / "forge"
    audio_dir = forge_root / "s2e_multimodal_v3_and_classroom" / "whiteboard_audio_1212" / "h_math"
    audio_dir.mkdir(parents=True)
    clip = audio_dir / "h_math.u01.t01_f1_zh.opus"
    clip.write_bytes(b"OggS-fake-opus")

    monkeypatch.setenv("LUCERN_DEV_FORGE_ROOT", str(forge_root))
    deck = whiteboard_compiler.compile_whiteboard_deck("h_math.u01.t01.s1", path_id="p_aud")
    assert deck.frames[0].narration.tts_fallback_mode == "opus_pack"
    assert deck.frames[0].narration.audio_url == "/api/mastery-paths/whiteboard-audio/h_math/h_math.u01.t01_f1_zh.opus"

    app = FastAPI()
    app.include_router(enrichment_router, prefix="/api/mastery-paths", tags=["mastery-path"])
    client = TestClient(app)

    # 1. KP enrichment
    kp_resp = client.get("/api/mastery-paths/enrichment/kp/u_calc.u01.t01.s1")
    assert kp_resp.status_code == 200
    kp_dto = MasteryKpEnrichmentResponse.model_validate(kp_resp.json())
    assert kp_dto.kaoyan_bilingual.has_enrichment is True
    assert client.get("/api/mastery-paths/enrichment/kp/bad..kp").status_code == 400

    # 2. Unit enrichment
    unit_resp = client.get("/api/mastery-paths/enrichment/unit/u_calc/u_calc.u01")
    assert unit_resp.status_code == 200
    unit_dto = MasteryUnitEnrichmentResponse.model_validate(unit_resp.json())
    assert unit_dto.boss_count >= 1
    assert client.get("/api/mastery-paths/enrichment/unit/BAD$SUBJ/u01").status_code == 400

    # 3. Bridge enrichment
    br_resp = client.get("/api/mastery-paths/enrichment/bridge/h_bio.u01.t03.s1/j_chem.u03.t07.s1")
    assert br_resp.status_code == 200
    br_dto = MasteryBridgeEnrichmentResponse.model_validate(br_resp.json())
    assert br_dto.edge_id == "HB-01" and br_dto.bridge_hook_zh
    assert client.get("/api/mastery-paths/enrichment/bridge/h_bio.u01.t03.s1/nonexistent.u99.t99.s9").status_code == 404

    # 4. International catalog & whiteboard compatibility shells (uncalibrated AP/MIT packs retired)
    cat_resp = client.get("/api/mastery-paths/international/catalog")
    assert cat_resp.status_code == 200
    cat_dto = InternationalCatalogResponse.model_validate(cat_resp.json())
    assert cat_dto.total_courses == 0
    assert cat_dto.total_rows == 0
    assert cat_dto.courses == []

    assert client.get("/api/mastery-paths/international/whiteboard/intl_ap_calc_bc.u01.k01").status_code == 404
    assert client.get("/api/mastery-paths/international/whiteboard/intl_missing.u01.k99").status_code == 404

    # 5. Audio clip hit (200 audio/ogg), miss (404 install_pack_id), and traversal guard (400)
    aud_hit = client.get("/api/mastery-paths/whiteboard-audio/h_math/h_math.u01.t01_f1_zh.opus")
    assert aud_hit.status_code == 200
    assert aud_hit.headers["content-type"].startswith("audio/ogg")
    assert aud_hit.content == b"OggS-fake-opus"

    aud_miss = client.get("/api/mastery-paths/whiteboard-audio/h_math/not_present.opus")
    assert aud_miss.status_code == 404
    assert aud_miss.json()["install_pack_id"] == "whiteboard-audio-1212"

    assert client.get("/api/mastery-paths/whiteboard-audio/evil_subj/x.opus").status_code == 400
    assert client.get("/api/mastery-paths/whiteboard-audio/h_math/bad.mp3").status_code == 400
    assert client.get("/api/mastery-paths/whiteboard-audio/h_math/..evil.opus").status_code == 400

    # 6. Full app OpenAPI operationId + x-contract-surface registration
    full_app = FastAPI()
    mount_module_routes(full_app, RouterLoader(full_app))
    doc = full_app.openapi()
    for path_key, op_id in (
        ("/api/mastery-paths/enrichment/kp/{kp_id}", "get_mastery_kp_enrichment"),
        ("/api/mastery-paths/enrichment/unit/{subject_id}/{unit_id}", "get_mastery_unit_enrichment"),
        ("/api/mastery-paths/enrichment/bridge/{src_kc}/{dst_kc}", "get_mastery_bridge_enrichment"),
        ("/api/mastery-paths/international/catalog", "get_international_catalog"),
        ("/api/mastery-paths/international/whiteboard/{kc_id}", "get_international_whiteboard"),
        ("/api/mastery-paths/whiteboard-audio/{subject_id}/{filename}", "get_whiteboard_audio_clip"),
    ):
        op = doc["paths"][path_key]["get"]
        assert op["operationId"] == op_id
        assert op["x-contract-surface"] == "browser"


def test_step_scaffold_runtime_diagram_fallback_variant_remix_and_kaoyan(monkeypatch) -> None:
    runtime = StepScaffoldRuntime()

    # Kaoyan enrichment + Remix variant
    s0 = StepScaffoldSessionResponse.model_validate(
        runtime.start_session(atlas_kc_id="u_calc.u01.t01.s1", mode="L1", seed=0)
    )
    assert s0.kaoyan_enrichment is not None
    assert s0.kaoyan_enrichment.trap_count >= 1 or s0.kaoyan_enrichment.multi_method_count >= 1
    assert s0.remix_available is True

    s1 = StepScaffoldSessionResponse.model_validate(
        runtime.start_session(atlas_kc_id="h_math.u01.t01.s1", mode="L1", seed=0)
    )
    s1_remix = StepScaffoldSessionResponse.model_validate(
        runtime.start_session(atlas_kc_id="h_math.u01.t01.s1", mode="L1", seed=1)
    )
    assert s1.remix_available is True
    assert s1.kaoyan_enrichment is None
    assert s1_remix.stem_zh != s1.stem_zh

    # Live scenes take precedence and must not be duplicated underneath.
    for kc_id, expected in (
        ("h_math.u02.t08.s1", "lucern_geom_v1"),
        ("j_math.u08.t09.s1", "html_kit_v2"),
    ):
        session = StepScaffoldSessionResponse.model_validate(
            runtime.start_session(atlas_kc_id=kc_id, mode="L1", seed=0)
        )
        assert session.visualizer_engine == expected
        assert session.visualizer_html and not session.diagram_svg

    # Exercise the actual static fallback and rejection paths as well.
    from deeptutor.services.practice import step_scaffold_runtime as steps

    monkeypatch.setattr(steps, "_render_step_visualizer", lambda *a, **kw: ("", {}))
    fallback = StepScaffoldSessionResponse.model_validate(
        runtime.start_session(atlas_kc_id="h_math.u02.t08.s1", mode="L1", seed=0)
    )
    assert "<svg" in fallback.diagram_svg.lower()
    original = store.instantiate_diagram_v2_svg
    invalid_svg = '<svg viewBox="0 0 100 100"><polyline points="0,0 5,5 9,2"/></svg>'
    monkeypatch.setattr(store, "instantiate_diagram_v2_svg", lambda *a, **kw: invalid_svg)
    assert store.get_diagram_v2("j_math.u08.t09.s1", require_visual_quality=False) is not None
    assert store.get_diagram_v2("j_math.u08.t09.s1", require_visual_quality=True) is None
    monkeypatch.setattr(store, "instantiate_diagram_v2_svg", original)
