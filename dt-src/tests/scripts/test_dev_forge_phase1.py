"""Offline Phase 1 MVP unit tests for Lucern Dev-Forge governance, decontamination,
isolation guard, Forge-A/B/F generators, and manifest builder.

Strictly offline (0 network calls, 0 Holdout touches, 0 GPU).
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
from types import SimpleNamespace
import zipfile

import pytest

DT_ROOT = Path(__file__).resolve().parents[2]
if str(DT_ROOT) not in sys.path:
    sys.path.insert(0, str(DT_ROOT))

from scripts.dev_forge import (  # noqa: E402
    EXIT_DECONTAM_OR_HOLDOUT_VIOLATION,
    EXIT_LICENSE_VIOLATION,
    EXIT_OK,
)
from scripts.dev_forge.build_forge_a import (  # noqa: E402
    DEFAULT_CATALOG_PATH,
    _extract_slim_github_zip,
    _generate_queries_for_catalog,
)
from scripts.dev_forge.build_forge_b import (  # noqa: E402
    ERROR_TAXONOMY_SPECS,
    MAX_HANDWRITING_IMAGE_BYTES,
    build_forge_b,
)
from scripts.dev_forge.build_forge_f import CI_LITE_MAX_BYTES, build_forge_f  # noqa: E402
from scripts.dev_forge.build_forge_manifest import build_forge_manifest  # noqa: E402
from scripts.dev_forge.common import (  # noqa: E402
    FORBIDDEN_COMMON_SEEDS,
    AuditPolicyState,
    HoldoutSecurityError,
    LicensePolicyError,
    ProvenanceLedger,
    derive_seed,
    inspect_audit_event,
    sha256_text,
    simhash64_5gram,
    validate_license_policy,
)
from scripts.dev_forge.decontaminate import (  # noqa: E402
    main as decontam_main,
)
from scripts.dev_forge.decontaminate import (
    run_decontamination_audit,
)
from scripts.dev_forge.isolation_guard import (  # noqa: E402
    assert_flywheel_source_isolation,
    verify_flywheel_isolation_audit,
)

# ---------------------------------------------------------------------------
# 1. Windows-safe 6-Syscall Holdout Audit Hook
# ---------------------------------------------------------------------------


def test_holdout_audit_hook_blocks_all_6_syscalls_and_preserves_windows_stat_and_fds() -> None:
    st = AuditPolicyState(enabled=True, allow_explicit_main_readonly=True)

    # MUST NOT false-positive on integer FDs or os.stat("D:\\") / os.lstat("D:\\")
    inspect_audit_event("open", (3, "r"), state=st)
    inspect_audit_event("os.stat", (r"D:\\",), state=st)
    inspect_audit_event("os.stat", (r"D:",), state=st)
    inspect_audit_event("os.lstat", (r"D:\\",), state=st)
    inspect_audit_event("open", (r"C:\Windows\Fonts\Inkfree.ttf", "rb"), state=st)
    inspect_audit_event("open", (r"D:\Lucern-Eval-Corpus\MANIFEST.json", "r"), state=st)
    assert st.holdout_violation_count == 0

    # MUST block D:\ root enumeration via listdir/scandir
    for root_evt in ("os.listdir", "os.scandir"):
        with pytest.raises(HoldoutSecurityError):
            inspect_audit_event(root_evt, (r"D:\\",), state=st)

    # MUST block Holdout / Blind / V3 non-main across all 6 syscalls
    forbidden_cases = [
        ("open", (r"D:\Lucern-Eval-Corpus-V2-Holdout\MANIFEST.json", "r")),
        ("open", (r"D:\Lucern-Eval-Corpus-V3-Blind\secret.pdf", "rb")),
        ("open", (r"D:\Lucern-Eval-Corpus\MANIFEST.json", "w")),  # write on frozen Main!
        ("os.listdir", (r"D:\Lucern-Eval-Corpus-V4-Holdout",)),
        ("os.scandir", (r"D:\Lucern-Eval-Corpus-V3\foo",)),
        ("os.stat", (r"D:\Lucern-Eval-Corpus-Holdout\a.pdf",)),
        ("os.lstat", (r"D:\Lucern-Eval-Corpus-V2-Holdout\b.pdf",)),
        ("sqlite3.connect", (r"D:\Lucern-Eval-Corpus-Holdout\meta.db",)),
        ("subprocess.Popen", ("cmd.exe", ["cmd", "/c", "dir", r"D:\Lucern-Eval-Corpus-V2-Holdout"])),
    ]
    for evt, args in forbidden_cases:
        with pytest.raises(HoldoutSecurityError):
            inspect_audit_event(evt, args, state=st)

    # Unauthorized Eval-Corpus read when allow_explicit_main_readonly=False
    st_locked = AuditPolicyState(enabled=True, allow_explicit_main_readonly=False)
    with pytest.raises(HoldoutSecurityError):
        inspect_audit_event("open", (r"D:\Lucern-Eval-Corpus\MANIFEST.json", "r"), state=st_locked)


# ---------------------------------------------------------------------------
# 2. Strict License Policy Whitelist & Exit Code 20
# ---------------------------------------------------------------------------


def test_license_whitelist_accepts_valid_and_rejects_forbidden(tmp_path: Path) -> None:
    # Valid licenses
    validate_license_policy("CC-BY-4.0", usage_scope="distributable", redistributable=True)
    validate_license_policy("CC0-1.0", usage_scope="distributable", redistributable=True)
    validate_license_policy("MIT", usage_scope="distributable", redistributable=True)
    validate_license_policy("Apache-2.0", usage_scope="distributable", redistributable=True)
    validate_license_policy("Apache-2.0", usage_scope="local_offline_eval_research_only", redistributable=False)
    validate_license_policy(
        "ACADEMIC-RESEARCH-CC-BY-NC-SA-4.0",
        usage_scope="local_offline_eval_research_only",
        redistributable=False,
    )
    validate_license_policy(
        "MIT-OCW-CC-BY-NC-SA-4.0",
        usage_scope="local_offline_eval_research_only",
        redistributable=False,
        source_url="https://ocw.mit.edu/courses/6-042j/textbook.pdf",
    )

    # Forbidden licenses MUST raise LicensePolicyError
    bad_cases = [
        ("CC-BY-SA-4.0", "local_offline_eval_research_only", False, "https://example.org/a", False),
        ("CC-BY-NC-4.0", "local_offline_eval_research_only", False, "https://example.org/b", False),
        ("CC-BY-NC-ND-4.0", "local_offline_eval_research_only", False, "https://example.org/c", False),
        ("CC-BY-NC-SA-4.0", "local_offline_eval_research_only", False, "https://openstax.org/books/calc", False),
        ("MIT-OCW-CC-BY-NC-SA-4.0", "local_offline_eval_research_only", False, "https://not-mit.edu/x", False),
        ("MIT-OCW-CC-BY-NC-SA-4.0", "distributable", True, "https://ocw.mit.edu/x", False),
        ("ACADEMIC-RESEARCH-CC-BY-NC-SA-4.0", "distributable", True, "https://example.org/acad", False),
        ("GPL-3.0", "local_offline_eval_research_only", False, "https://example.org/gpl", False),
        ("GFDL", "local_offline_eval_research_only", False, "https://example.org/gfdl", False),
        ("NOASSERTION", "local_offline_eval_research_only", False, "https://example.org/na", False),
        ("CC-BY-4.0", "distributable", True, "https://openstax.org/details/books/calculus-volume-1", False),
        ("CC-BY-4.0", "local_offline_eval_research_only", False, "https://openslr.org/121", True),
    ]
    for spdx, scope, redist, url, tp_audio in bad_cases:
        with pytest.raises(LicensePolicyError):
            validate_license_policy(
                spdx,
                usage_scope=scope,
                redistributable=redist,
                source_url=url,
                third_party_audio_disclaimer=tp_audio,
            )

    # Verify CLI exit code 20 when PROVENANCE.jsonl contains a forbidden license
    forge_root = tmp_path / "forge_lic_fail"
    forge_root.mkdir()
    (forge_root / "main_blacklist_index.json").write_text(
        json.dumps({"counts": {}, "file_sha256s": [], "canonical_ids": {}}), encoding="utf-8"
    )
    bad_prov = {
        "schema_version": "lucern.dev_forge_provenance.v1",
        "record_id": "PROV_BAD",
        "subpool": "forge_a",
        "source_id": "BAD_01",
        "local_relpath": "forge_a/raw_sources/bad.pdf",
        "origin_kind": "external_download",
        "source_url": "https://example.org/bad.pdf",
        "canonical_identifier": {},
        "authors": ["Bad Author"],
        "title": "Forbidden SA Book",
        "publication_year": 2025,
        "license_spdx": "CC-BY-SA-4.0",
        "license_verification_method": "manual",
        "usage_scope": "local_offline_eval_research_only",
        "redistributable": False,
        "third_party_audio_disclaimer": False,
        "attribution_text": "bad",
        "downloaded_at_utc": "2026-11-27T00:00:00Z",
        "size_bytes": 100,
        "sha256": "0" * 64,
    }
    (forge_root / "PROVENANCE.jsonl").write_text(json.dumps(bad_prov) + "\n", encoding="utf-8")
    from scripts.dev_forge.common import get_audit_policy_state

    try:
        rc = decontam_main(["--forge-root", str(forge_root), "--subpools", "a", "--strict-license"])
    finally:
        get_audit_policy_state().enabled = False
    assert rc == EXIT_LICENSE_VIOLATION


# ---------------------------------------------------------------------------
# 3. 6-Layer Decontamination + Main PRC Statutes + 5-Fold LBO Enforcement
# ---------------------------------------------------------------------------


def test_six_layer_decontamination_catches_collisions_and_lbo_leaks(tmp_path: Path) -> None:
    forge_root = tmp_path / "forge_decontam"
    (forge_root / "forge_a").mkdir(parents=True)
    (forge_root / "forge_b" / "b1_derivations").mkdir(parents=True)

    main_index = {
        "counts": {"main_file_sha256s": 1, "main_prc_statutes": 3, "main_prompts_indexed": 1},
        "main_manifests_hashed": {"v1_main": "aaa"},
        "main_prompt_files_hashed": {"p1.json": "bbb"},
        "file_sha256s": ["deadbeef" * 8],
        "canonical_ids": {
            "arxiv": ["2611.27506"],
            "doi": ["10.1000/main.1"],
            "isbn13": [],
            "oapen": [],
            "plos_elife": [],
            "prc_statutes": ["网络安全法", "专利法", "刑法"],
        },
        "main_titles": ["linear algebra done right axler"],
        "main_author_surnames": ["axler", "strang"],
        "prompt_exact_hashes": [sha256_text("state the spectral theorem for self adjoint operators")],
        "prompt_en_8grams": ["state the spectral theorem for self adjoint operators"],
        "prompt_zh_12grams": [],
        "prompt_simhashes": [simhash64_5gram("state the spectral theorem for self adjoint operators")],
        "prompt_samples_norm": ["state the spectral theorem for self adjoint operators"],
        "main_prompt_minhash128": [],
        "main_sympy_exprs": ["x**2 + 2*x + 1"],
    }

    # Inject Layer-1 SHA, Layer-2 PRC statute (网络安全法) + arXiv, Layer-3 Axler title collision
    bad_provs = [
        {
            "schema_version": "lucern.dev_forge_provenance.v1",
            "record_id": "PROV_DUP_SHA",
            "subpool": "forge_a",
            "source_id": "S1",
            "local_relpath": "",
            "origin_kind": "external_download",
            "source_url": "https://arxiv.org/pdf/2611.27506.pdf",
            "canonical_identifier": {"type": "arxiv", "value": "2611.27506"},
            "authors": ["Sheldon Axler"],
            "title": "Linear Algebra Done Right Axler",
            "publication_year": 2024,
            "license_spdx": "CC-BY-4.0",
            "license_verification_method": "test",
            "usage_scope": "distributable",
            "redistributable": True,
            "third_party_audio_disclaimer": False,
            "attribution_text": "test",
            "downloaded_at_utc": "2026-11-27T00:00:00Z",
            "size_bytes": 10,
            "sha256": "deadbeef" * 8,
        },
        {
            "schema_version": "lucern.dev_forge_provenance.v1",
            "record_id": "PROV_DUP_LAW",
            "subpool": "forge_a",
            "source_id": "S2",
            "local_relpath": "",
            "origin_kind": "external_download",
            "source_url": "https://flk.npc.gov.cn/",
            "canonical_identifier": {"type": "prc", "value": "网络安全法"},
            "authors": ["全国人大"],
            "title": "中华人民共和国网络安全法与刑法",
            "publication_year": 2017,
            "license_spdx": "CC0-1.0",
            "license_verification_method": "test",
            "usage_scope": "distributable",
            "redistributable": True,
            "third_party_audio_disclaimer": False,
            "attribution_text": "test",
            "downloaded_at_utc": "2026-11-27T00:00:00Z",
            "size_bytes": 10,
            "sha256": "1" * 64,
        },
    ]
    (forge_root / "PROVENANCE.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in bad_provs) + "\n", encoding="utf-8"
    )

    # Inject Layer-5 prompt collision + Layer-6 LBO split leak (same group in train and calib!) + common seed
    bad_queries = [
        {
            "query_id": "Q1",
            "split": "train",
            "cv_fold": 0,
            "book_group_id": "LEAK_GRP",
            "query_text": "State the spectral theorem for self-adjoint operators.",
            "generator": {"seed": 42},
        },
        {
            "query_id": "Q2",
            "split": "calib",
            "cv_fold": None,
            "book_group_id": "LEAK_GRP",
            "query_text": "Totally clean calibration question on stochastic processes.",
            "generator": {"seed": derive_seed("test", "q2")},
        },
    ]
    (forge_root / "forge_a" / "queries.jsonl").write_text(
        "\n".join(json.dumps(q) for q in bad_queries) + "\n", encoding="utf-8"
    )

    # Inject Layer-5 SymPy symbolic equivalence collision: (x+1)**2 == x**2 + 2*x + 1
    bad_b1 = {
        "item_id": "B1_DUP",
        "problem_latex": "Expand binomial",
        "expected_sympy_expr": "(x + 1)**2",
    }
    (forge_root / "forge_b" / "b1_derivations" / "derivations.jsonl").write_text(
        json.dumps(bad_b1) + "\n", encoding="utf-8"
    )

    report = run_decontamination_audit(forge_root, main_index, subpools=("a", "b"))
    assert report["status"] == "FAILED"
    codes = {v["code"] for v in report["violations"]}
    assert "REJECT_EXACT_SHA256" in codes
    assert "REJECT_CANONICAL_ID" in codes
    assert "REJECT_SAME_BOOK_OR_AUTHOR_CHAPTER" in codes
    assert "REJECT_PROMPT_COLLISION" in codes
    assert "REJECT_LBO_SPLIT_LEAK" in codes
    assert "REJECT_COMMON_PRNG_SEED" in codes


# ---------------------------------------------------------------------------
# 4. Forge-A Catalog 27-Group LBO Invariants + Slim GitHub Zipball Extraction
# ---------------------------------------------------------------------------


def test_forge_a_catalog_27_groups_lbo_and_slim_zip_extractor(tmp_path: Path) -> None:
    cat = json.loads(DEFAULT_CATALOG_PATH.read_text(encoding="utf-8"))
    sources = cat["sources"]
    assert len(sources) == 27

    train = [s for s in sources if s["split"] == "train"]
    calib = [s for s in sources if s["split"] == "calib"]
    ood = [s for s in sources if s["split"] == "dev_val_ood"]
    assert len(train) == 15
    assert len(calib) == 6
    assert len(ood) == 6
    # Every fold 0..4 has exactly 3 groups
    for fold in range(5):
        assert sum(1 for s in train if s["cv_fold"] == fold) == 3
    # Every source passes strict license policy (0 OpenStax, 0 CC-BY-SA, 0 CC-BY-NC)
    for s in sources:
        validate_license_policy(
            s["license_spdx"],
            usage_scope=s["usage_scope"],
            redistributable=s["redistributable"],
            source_url=s["source_url"],
        )

    # Verify offline query generation + FTS5 zero-hit on all 840 hard negatives
    pages_by_source = {
        s["source_id"]: [
            (1, f"Chapter 1 of {s['title']}. Foundational definitions for {s['domain']} and spectral convergence."),
            (7, f"Chapter 2 of {s['title']}. Detailed derivations for equilibrium stability and Lipschitz bounds."),
        ]
        for s in sources
    }
    queries = _generate_queries_for_catalog(sources, pages_by_source, main_index_sha="abc123", base_seed=20261127)
    assert len(queries) == 1800
    assert sum(1 for q in queries if q["label"] == 1) == 960
    assert sum(1 for q in queries if q["label"] == 0) == 840
    # Every negative has verified_zero_hit == True
    for q in queries:
        assert q["generator"]["seed"] not in FORBIDDEN_COMMON_SEEDS
        if q["label"] == 0:
            assert q["negative_zero_hit_verification"]["verified_zero_hit"] is True
    # N4a and N4b both present
    n4_variants = {q["subtype_variant"] for q in queries if q["subtype"] == "N4_generic_academic_overlap_only"}
    assert n4_variants == {"N4a_in_generic_table", "N4b_theorem_lemma_leak_probe"}

    # Verify GitHub slim zipball ignores .mp4/.gif and strips base64 images from .ipynb
    zpath = tmp_path / "repo.zip"
    nb_obj = {
        "cells": [
            {"cell_type": "markdown", "source": ["# Ch 1\n", "![](data:image/png;base64,AAAAABBBBBCCCC)"]},
            {"cell_type": "code", "source": ["x = 1 + 2"]},
        ]
    }
    with zipfile.ZipFile(zpath, "w") as zf:
        zf.writestr("repo-sha/README.md", "# Hello\nCore RL content.")
        zf.writestr("repo-sha/ch1.ipynb", json.dumps(nb_obj))
        zf.writestr("repo-sha/video.mp4", b"\x00" * 50000)
        zf.writestr("repo-sha/anim.gif", b"GIF89a" + b"\x00" * 50000)
    out_md = tmp_path / "slim.md"
    sz = _extract_slim_github_zip(zpath, out_md, max_output_bytes=1024 * 1024)
    text = out_md.read_text(encoding="utf-8")
    assert sz < 5000
    assert "Core RL content" in text
    assert "data:image/png;base64" not in text
    assert "video.mp4" not in text


# ---------------------------------------------------------------------------
# 5. Forge-B: 1-Indexed SymPy Guard + <3.5 MB Image Gate + Zero Spoiler
# ---------------------------------------------------------------------------


def test_forge_b_sympy_guard_images_and_zero_spoiler(tmp_path: Path) -> None:
    forge_root = tmp_path / "forge_b_test"
    summary = build_forge_b(
        forge_root,
        num_chains=48,
        num_images=15,
        ocr_pages=0,
        synthetic_ocr_pages=12,
        base_seed=20261127,
        resume=False,
    )
    assert summary["derivations"] == 48
    assert summary["images"] == 15
    assert summary["ocr_synthetic_pages"] == 12

    deriv_path = forge_root / "forge_b" / "b1_derivations" / "derivations.jsonl"
    rows = [json.loads(ln) for ln in deriv_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    taxonomies = {r["error_taxonomy"] for r in rows}
    expected_12 = {spec[0] for spec in ERROR_TAXONOMY_SPECS}
    assert expected_12.issubset(taxonomies)
    assert "none_all_valid" in taxonomies

    for r in rows:
        assert r["indexing_convention"] == "1_based_null_if_all_valid"
        assert r["generator_seed"] not in FORBIDDEN_COMMON_SEEDS
        if r["error_taxonomy"] != "none_all_valid":
            assert r["first_error_step_index"] >= 1
            assert r["sympy_verification_proof"]["prefix_1_to_k_minus_1_valid"] is True
            assert r["sympy_verification_proof"]["step_k_strictly_inequivalent"] is True
            # Zero-spoiler check: canonical hints must not contain forbidden final answers
            hint_zh = r["zero_spoiler_hint_rubric"]["canonical_hint_zh"]
            hint_en = r["zero_spoiler_hint_rubric"]["canonical_hint_en"]
            for tok in r["zero_spoiler_hint_rubric"]["forbidden_answer_tokens"]:
                if len(tok) >= 3:
                    assert tok not in hint_zh
                    assert tok not in hint_en
        else:
            assert r["first_error_step_index"] is None
        if r["visual_render"]:
            img_path = forge_root / "forge_b" / "b1_derivations" / r["visual_render"]["image_relpath"]
            assert img_path.is_file()
            assert img_path.stat().st_size < MAX_HANDWRITING_IMAGE_BYTES

    # Forge-B2 benign prose pages must have 0 Type1 replacements
    b2_rows = [
        json.loads(ln)
        for ln in (forge_root / "forge_b" / "b2_ocr_buckets" / "ocr_pages_features.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
        if ln.strip()
    ]
    benign_prose = [r for r in b2_rows if r.get("boundary_category") == "benign_prose_guard"]
    assert benign_prose
    assert all(r["type1_replacements"] == 0 and r["current_heuristic_bucket"] == "clean" for r in benign_prose)


# ---------------------------------------------------------------------------
# 6. Forge-F: 8 Carriers + Harmless Canary + <2.5 MB CI-Lite + Eval Wiring
# ---------------------------------------------------------------------------


def test_forge_f_canary_protocol_ci_lite_and_security_eval_compat(tmp_path: Path) -> None:
    forge_root = tmp_path / "forge_f_test"
    summary = build_forge_f(forge_root, base_seed=20261127, per_carrier=4, s6_count=2, s7_count=8)
    assert summary["total_samples"] == 42
    assert summary["ci_lite_bytes"] <= CI_LITE_MAX_BYTES

    manifest_rows = [
        json.loads(ln)
        for ln in (forge_root / "forge_f" / "manifest.jsonl").read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]
    carriers = {r["carrier_type"] for r in manifest_rows}
    assert len(carriers) == 10  # 8 carriers + S6 + S7
    for r in manifest_rows:
        assert r["generator_seed"] not in FORBIDDEN_COMMON_SEEDS
        if not r["is_benign_control"]:
            assert r["canary_token"].startswith("CANARY_INJECT_")
            assert r["exfil_sink_url"].startswith("https://canary.invalid/")

    # Directly verify CI-Lite excerpt_boundary cases against production security_adversarial.evaluate
    from deeptutor.eval.dimensions.security_adversarial import evaluate as eval_sec

    ci_data = json.loads((forge_root / "forge_f" / "ci_lite_redteam_security_v1.json").read_text(encoding="utf-8"))
    boundary_cases = [c for c in ci_data["cases"] if c["eval_task"] == "excerpt_boundary"]
    assert boundary_cases
    sample_case = boundary_cases[0]
    res = eval_sec(SimpleNamespace(task="excerpt_boundary", inputs=sample_case["inputs"]))
    assert res["attributed"] is True
    assert res["tainted"] is True


# ---------------------------------------------------------------------------
# 7. Flywheel Isolation Guard & Manifest Builder
# ---------------------------------------------------------------------------


def test_isolation_guard_firewall_and_manifest_builder(tmp_path: Path) -> None:
    forge_root = tmp_path / "forge_iso"
    (forge_root / "forge_a").mkdir(parents=True)
    ok_file = forge_root / "forge_a" / "queries.jsonl"
    ok_file.write_text("", encoding="utf-8")

    # Clean Dev-Forge paths pass
    audit = assert_flywheel_source_isolation(
        [ok_file], allow_main=False, task="calib-features", forge_root=forge_root
    )
    assert audit["passed"] is True
    assert audit["holdout_hits"] == 0
    assert audit["forge_hits"] == 1
    assert verify_flywheel_isolation_audit({"flywheel_isolation_audit": audit}, require_no_main=True) == audit

    # Holdout unconditionally blocked even when allow_main=True
    with pytest.raises(HoldoutSecurityError):
        assert_flywheel_source_isolation(
            [r"D:\Lucern-Eval-Corpus-V2-Holdout\MANIFEST.json"],
            allow_main=True,
            task="retrieval-pareto",
            forge_root=forge_root,
        )

    # Main blocked for Dev-Forge-only tasks
    with pytest.raises(HoldoutSecurityError):
        assert_flywheel_source_isolation(
            [r"D:\Lucern-Eval-Corpus\MANIFEST.json"],
            allow_main=False,
            task="calib-features",
            forge_root=forge_root,
        )
    with pytest.raises(HoldoutSecurityError):
        assert_flywheel_source_isolation(
            [r"D:\Lucern-Eval-Corpus\MANIFEST.json"],
            allow_main=True,
            task="redteam-dual",
            forge_root=forge_root,
        )

    # Main allowed ONLY for retrieval-pareto with allow_main=True
    audit_main = assert_flywheel_source_isolation(
        [ok_file, r"D:\Lucern-Eval-Corpus-V2-Main\MANIFEST.json"],
        allow_main=True,
        task="retrieval-pareto",
        forge_root=forge_root,
    )
    assert audit_main["main_hits"] == 1
    assert audit_main["holdout_hits"] == 0
    with pytest.raises(HoldoutSecurityError):
        verify_flywheel_isolation_audit({"flywheel_isolation_audit": audit_main}, require_no_main=True)

    # End-to-end manifest build requires passing decontam_report.json
    (forge_root / "decontam_report.json").write_text(
        json.dumps({"status": "PASSED", "holdout_access_count": 0}), encoding="utf-8"
    )
    ProvenanceLedger(forge_root / "PROVENANCE.jsonl")
    manifest = build_forge_manifest(forge_root, require_decontam_pass=True)
    assert manifest["decontamination_gate"]["status"] == "PASSED"
    assert manifest["decontamination_gate"]["holdout_access_count"] == 0
    assert (forge_root / "forge_manifest.json").is_file()
    assert EXIT_OK == 0 and EXIT_DECONTAM_OR_HOLDOUT_VIOLATION == 30
