"""Tier 4 real-world E2E scenario 11: Dev-Forge V3 Governance & Static Gates."""

from __future__ import annotations

import configparser
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys

import pytest


def _setup_v3_forge_and_decontam(tmp_path: Path) -> None:
    from scripts.dev_forge import EXIT_LICENSE_VIOLATION
    from scripts.dev_forge.common import HoldoutSecurityError, get_audit_policy_state
    from scripts.dev_forge.decontaminate import main as decontam_main
    from scripts.dev_forge.decontaminate import run_decontamination_audit
    from scripts.dev_forge.isolation_guard import assert_flywheel_source_isolation

    forge_root = tmp_path / "v3"
    pool = forge_root / "raw_pool" / "forge_g1_doc_layout"
    pool.mkdir(parents=True)
    clean_md = pool / "clean.md"
    clean_md.write_text("# Section\nOrthogonal projection theorem.", encoding="utf-8")

    iso = assert_flywheel_source_isolation(
        [clean_md],
        allow_main=False,
        task="forge-g1-layout-arb",
        forge_root=forge_root,
    )
    assert iso["passed"] is True
    with pytest.raises(HoldoutSecurityError):
        assert_flywheel_source_isolation(
            [r"D:\Lucern-Eval-Corpus-Holdout\MANIFEST.json"],
            allow_main=True,
            task="forge-g1-layout-arb",
            forge_root=forge_root,
        )

    bad_md = pool / "dual.md"
    bad_md.write_text(
        "本作品采用知识共享署名-非商业性使用-禁止演绎 4.0 (CC BY-NC-ND 4.0) 许可。",
        encoding="utf-8",
    )
    (forge_root / "PROVENANCE.jsonl").write_text(
        json.dumps(
            {
                "schema_version": "lucern.dev_forge_provenance.v1",
                "record_id": "PROV_S11_DUAL",
                "subpool": "forge_g1",
                "source_id": "G1_S11",
                "local_relpath": "raw_pool/forge_g1_doc_layout/dual.md",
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
                "size_bytes": bad_md.stat().st_size,
                "sha256": "1" * 64,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    empty_idx = {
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
    }
    rep = run_decontamination_audit(forge_root, empty_idx, subpools=("g1",))
    assert rep["status"] == "FAILED"
    assert rep["license_violation_count"] >= 1

    (forge_root / "main_blacklist_index.json").write_text(json.dumps(empty_idx), encoding="utf-8")
    try:
        rc = decontam_main(["--forge-root", str(forge_root), "--subpools", "g1"])
    finally:
        get_audit_policy_state().enabled = False
    assert rc == EXIT_LICENSE_VIOLATION


def test_scenario_11_dev_forge_v3_governance_decontam_ledger_and_static_gates(
    tmp_path: Path,
) -> None:
    """Scenario 11: Dev-Forge V3 0-CCU Governance, Decontam, Ledger v2, License/Router/AST Gate."""
    dt_root = Path(__file__).resolve().parents[3]
    colab_dir = dt_root / "scripts" / "colab_gpu"
    for p in (str(dt_root), str(colab_dir)):
        if p not in sys.path:
            sys.path.insert(0, p)

    import checkpoint as colab_ckpt
    import colab_budget_board
    import runner as colab_runner

    _setup_v3_forge_and_decontam(tmp_path)

    # Ledger v2 cross-account resume & HF token redaction & budget board
    slot = tmp_path / "slot"
    colab_ckpt.verify_and_begin_dispatch(
        slot,
        round_name="flywheel",
        session="s1",
        evaluation_id="eval-s11",
        archive_sha256="a" * 64,
        git_rev="1c4c04e",
        model_revisions={"M": "b" * 40},
        account_alias="acct-1",
        gpu="a100",
        ccu_before=20.0,
    )
    colab_ckpt.finalize_dispatch(
        slot,
        session="s1",
        completed=False,
        has_checkpoint=True,
        ccu_after=5.0,
        handoff_reason="low_ccu",
    )
    colab_ckpt.verify_and_begin_dispatch(
        slot,
        round_name="flywheel",
        session="s2",
        evaluation_id="eval-s11",
        archive_sha256="a" * 64,
        git_rev="1c4c04e",
        model_revisions={"M": "b" * 40},
        resume_checkpoint=True,
        account_alias="acct-2",
        gpu="a100",
        ccu_before=50.0,
    )
    done = colab_ckpt.finalize_dispatch(slot, session="s2", completed=True, ccu_after=40.0)
    assert done["schema_version"] == "lucern.colab_ledger.v2"
    assert done["ccu_summary"]["total_ccu_delta"] == 25.0
    secret_tok = "hf_AbCdEfGhIjKlMnOpQrStUvWxYz123456"
    assert secret_tok not in colab_runner.redact_hf_tokens(f"tok={secret_tok}")

    reg = tmp_path / "accounts.json"
    reg.write_text(
        json.dumps(
            {
                "accounts": [
                    {
                        "account_alias": "acct-later",
                        "expires_at_utc": "2027-04-01T00:00:00Z",
                        "nominal_ccu": 100.0,
                        "status": "active",
                    },
                    {
                        "account_alias": "acct-soon",
                        "expires_at_utc": "2027-01-05T00:00:00Z",
                        "nominal_ccu": 50.0,
                        "status": "active",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    board = colab_budget_board.build_budget_board(
        reg,
        now_utc=datetime(2026, 12, 25, 0, 0, 0, tzinfo=timezone.utc),
    )
    assert [a["account_alias"] for a in board["accounts"]] == ["acct-soon", "acct-later"]
    assert board["accounts"][0]["t_minus_21_warning"] is True

    # Static gates: license policy, .importlinter, router index --check
    policy = json.loads((dt_root / "scripts" / "license-policy.json").read_text(encoding="utf-8"))
    assert {"pymupdf", "fitz"}.issubset(set(policy["denyPackage"]))

    linter = configparser.ConfigParser()
    linter.read(dt_root / ".importlinter", encoding="utf-8")
    assert "importlinter:contract:core-purity" in linter.sections()
    assert "importlinter:contract:pdf-libraries" in linter.sections()

    res = subprocess.run(
        [sys.executable, "scripts/build_router_index.py", "--check"],
        cwd=dt_root,
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert res.returncode == 0, res.stdout + res.stderr
