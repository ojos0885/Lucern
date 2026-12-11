"""Tier 3 pairwise cross-feature E2E tests: Multi-User, Audit, Backup, PDF OCG & Dev-Forge V3."""

from __future__ import annotations

import configparser
from io import BytesIO
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import zipfile

import pytest

from deeptutor.services.pdf_backend import open_pdf_bytes
from deeptutor.services.pdf_backend.pypdf_ops import write_cropped_single_page_pdf
from deeptutor.services.pdf_backend.safe_text import inspect_visual_primitives
from deeptutor.services.pdf_backend.types import PdfRect
from deeptutor.utils.latex.scanner import extract_math_islands
from tests.e2e_unified.helpers import make_pdf_bytes, seed_reading_material


def _register_user_workspace(
    client,
    headers: dict[str, str],
    root: Path,
    name: str,
) -> str:
    ws_dir = (root / "workspaces" / name).resolve()
    ws_dir.mkdir(parents=True, exist_ok=True)
    resp = client.post(
        "/api/settings/workspace/registrations",
        headers=headers,
        json={"name": name, "path": str(ws_dir)},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["workspace"]["workspace_id"]


def test_pair_multi_user_jwt_workspace_override_and_surface_isolation(
    e2e_auth_app,
) -> None:
    """Pair multi-user JWT + X-DeepTutor-Workspace override + reading isolation."""
    client = e2e_auth_app.client
    env = e2e_auth_app.env

    alice = e2e_auth_app.seed_user("alice_pair", role="user")
    e2e_auth_app.seed_user("bob_pair", role="user")
    alice_hdrs = e2e_auth_app.make_headers("alice_pair")
    bob_hdrs = e2e_auth_app.make_headers("bob_pair")

    ws_a1 = _register_user_workspace(client, alice_hdrs, env["root"], "alice_ws1")
    ws_a2 = _register_user_workspace(client, alice_hdrs, env["root"], "alice_ws2")

    acc_put = client.put(
        "/api/settings/learning-profile",
        headers=alice_hdrs,
        json={"scope": "account", "initialized": True, "cognitive_band": "foundational"},
    )
    assert acc_put.status_code == 200, acc_put.text

    ws_put = client.put(
        "/api/settings/learning-profile",
        headers={**alice_hdrs, "X-DeepTutor-Workspace": ws_a1},
        json={"scope": "workspace", "cognitive_band": "research_pro"},
    )
    assert ws_put.status_code == 200, ws_put.text
    assert ws_put.json()["effective"]["cognitive_band"] == "research_pro"

    ws2_get = client.get(
        "/api/settings/learning-profile",
        headers={**alice_hdrs, "X-DeepTutor-Workspace": ws_a2},
    )
    assert ws2_get.status_code == 200, ws2_get.text
    assert ws2_get.json()["effective"]["cognitive_band"] == "foundational"

    bob_prof = client.get("/api/settings/learning-profile", headers=bob_hdrs)
    assert bob_prof.status_code == 200, bob_prof.text
    assert bob_prof.json()["effective"]["cognitive_band"] == "undergrad_exam"

    mat = seed_reading_material(
        env,
        title="Alice Private Paper",
        pages_text=["Alice confidential theorem."],
        material_kind="paper",
        owner_user_id=alice["id"],
        workspace_id=ws_a1,
    )

    bob_mat = client.get(f"/api/reading/materials/{mat['material_id']}", headers=bob_hdrs)
    assert bob_mat.status_code in {403, 404}


def test_pair_ocproperties_off_stripping_visual_primitives_and_crop(tmp_path: Path) -> None:
    """Pair safe_text /OCProperties /OFF stripping + inspect_visual_primitives + crop."""
    pdf_bytes = make_pdf_bytes(
        ["Base visible theorem statement."],
        with_oc_off_layer=True,
        with_vector_rect=True,
    )

    with open_pdf_bytes(pdf_bytes) as doc:
        page0 = doc[0]
        full_text = page0.extract_text()
        assert "OC_VISIBLE_LAYER_TEXT" in full_text
        assert "Base visible theorem statement." in full_text
        assert "CANARY_OFF_LAYER_SECRET" not in full_text

        geom = doc.inspect_geometry(0)
        with page0._page() as raw_page:
            prims = inspect_visual_primitives(raw_page, geom)
        assert len(prims["paths"]) >= 1

    src_pdf = tmp_path / "src.pdf"
    dst_pdf = tmp_path / "cropped.pdf"
    src_pdf.write_bytes(pdf_bytes)
    write_cropped_single_page_pdf(
        src_pdf,
        0,
        crop_norm=PdfRect(0.0, 0.0, 1.0, 1.0),
        rotation_deg=0,
        dst_path=dst_pdf,
    )
    with open_pdf_bytes(dst_pdf.read_bytes()) as cropped_doc:
        cropped_page = cropped_doc[0]
        cropped_text = cropped_page.extract_text()
        cropped_geom = cropped_doc.inspect_geometry(0)
        with cropped_page._page() as raw_cropped:
            cropped_prims = inspect_visual_primitives(raw_cropped, cropped_geom)
    assert "CANARY_OFF_LAYER_SECRET" not in cropped_text
    assert "Base visible theorem statement." in cropped_text
    assert len(cropped_prims["paths"]) >= 1


def test_pair_dev_forge_v3_decontaminate_isolation_license_and_importlinter(
    tmp_path: Path,
) -> None:
    """Pair Dev-Forge V3 decontaminate + isolation_guard + check_licenses + .importlinter."""
    dt_root = Path(__file__).resolve().parents[3]
    if str(dt_root) not in sys.path:
        sys.path.insert(0, str(dt_root))

    from scripts.dev_forge.common import HoldoutSecurityError
    from scripts.dev_forge.decontaminate import run_decontamination_audit
    from scripts.dev_forge.isolation_guard import assert_flywheel_source_isolation

    forge_root = tmp_path / "v3"
    pool_dir = forge_root / "raw_pool" / "forge_g1_doc_layout"
    pool_dir.mkdir(parents=True)
    clean_file = pool_dir / "clean.md"
    clean_file.write_text("# Clean Sample\nEigenvalue decomposition.", encoding="utf-8")

    iso = assert_flywheel_source_isolation(
        [clean_file],
        allow_main=False,
        task="forge-g1-layout-arb",
        forge_root=forge_root,
    )
    assert iso["passed"] is True

    with pytest.raises(HoldoutSecurityError):
        assert_flywheel_source_isolation(
            [r"D:\Lucern-Eval-Corpus\MANIFEST.json"],
            allow_main=True,
            task="forge-g1-layout-arb",
            forge_root=forge_root,
        )

    bad_file = pool_dir / "bad_lic.md"
    bad_file.write_text(
        "本作品采用知识共享署名-非商业性使用-禁止演绎 4.0 (CC BY-NC-ND 4.0) 许可。",
        encoding="utf-8",
    )
    (forge_root / "PROVENANCE.jsonl").write_text(
        json.dumps(
            {
                "schema_version": "lucern.dev_forge_provenance.v1",
                "record_id": "PROV_PAIR_DUAL",
                "subpool": "forge_g1",
                "source_id": "G1_PAIR",
                "local_relpath": "raw_pool/forge_g1_doc_layout/bad_lic.md",
                "origin_kind": "external_download",
                "source_url": "https://github.com/example/book",
                "canonical_identifier": {},
                "authors": ["Author"],
                "title": "Clean Title",
                "publication_year": 2025,
                "license_spdx": "MIT",
                "license_verification_method": "github",
                "usage_scope": "distributable",
                "redistributable": True,
                "third_party_audio_disclaimer": False,
                "attribution_text": "MIT",
                "downloaded_at_utc": "2026-11-29T00:00:00Z",
                "size_bytes": bad_file.stat().st_size,
                "sha256": "1" * 64,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    report = run_decontamination_audit(
        forge_root,
        {
            "counts": {},
            "file_sha256s": [],
            "canonical_ids": {},
            "main_titles": [],
            "main_author_surnames": [],
            "prompt_exact_hashes": [],
            "prompt_en_8grams": [],
            "prompt_zh_12grams": [],
            "prompt_simhashes": [],
            "prompt_samples_norm": [],
            "main_prompt_shingles": [],
            "main_sympy_exprs": [],
        },
        subpools=("g1",),
    )
    assert report["status"] == "FAILED"
    assert any(v["code"] == "REJECT_DUAL_LICENSE_PROSE" for v in report["violations"])

    policy = json.loads((dt_root / "scripts" / "license-policy.json").read_text(encoding="utf-8"))
    assert "pymupdf" in policy["denyPackage"] and "fitz" in policy["denyPackage"]

    cfg = configparser.ConfigParser()
    cfg.read(dt_root / ".importlinter", encoding="utf-8")
    assert "deeptutor.core" in cfg["importlinter:contract:core-purity"]["source_modules"]
    assert "pypdfium2" in cfg["importlinter:contract:pdf-libraries"]["forbidden_modules"]

    router_check = subprocess.run(
        [sys.executable, "scripts/build_router_index.py", "--check"],
        cwd=dt_root,
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert router_check.returncode == 0, router_check.stdout + router_check.stderr
