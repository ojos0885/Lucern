"""Tier 2 boundary, negative, and security tests for F2 (Dev-Forge V3 0-CCU Governance & Static Gates)."""

from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

_DT_SRC = Path(__file__).resolve().parents[3]
_COLAB_DIR = _DT_SRC / "scripts" / "colab_gpu"
if str(_COLAB_DIR) not in sys.path:
    sys.path.insert(0, str(_COLAB_DIR))

from runner import is_transient_503, redact_hf_tokens  # noqa: E402

from scripts.dev_forge.common import (  # noqa: E402
    BudgetExceededError,
    HoldoutSecurityError,
    LicensePolicyError,
    assert_disk_budget,
    get_audit_policy_state,
    sha256_text,
    simhash64_5gram,
    validate_license_policy,
)
from scripts.dev_forge.decontaminate import (  # noqa: E402
    _extract_canonical_ids,
    _strip_and_expand_latex,
    build_main_blacklist_index,
    run_decontamination_audit,
)
from scripts.dev_forge.isolation_guard import (  # noqa: E402
    assert_flywheel_source_isolation,
)


def test_f02_decontaminate_d1_to_d9_catch_layers(tmp_path: Path) -> None:
    """Decontamination D1-D9 catches shingle, SimHash, OpenReview/ACL, macro, cross-lingual, dual-license."""
    mpath = tmp_path / "MANIFEST.json"
    mpath.write_text(
        json.dumps(
            {
                "files": [
                    {
                        "path": "papers/ot_pde.pdf",
                        "sha256": "bb" * 32,
                        "title": "Optimal Transport Methods for Differential Equations",
                        "authors": ["Claire Vandenberg"],
                        "doi": "10.1234/main.ot.2025",
                        "openreview_id": "OrMainId1234",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    ppath = tmp_path / "prompts.json"
    ppath.write_text(
        json.dumps(
            [
                {
                    "prompt": "Derive the KKT condition for x^2 + 3*x = 10 using Theorem 4.2.",
                    "reference": "https://openreview.net/forum?id=OrPromptId99 and 2024.acl-long.42",
                }
            ]
        ),
        encoding="utf-8",
    )
    built = build_main_blacklist_index(
        tmp_path / "idx.json",
        manifest_paths=[mpath],
        prompt_paths=[ppath],
    )
    assert "OrMainId1234" in built["canonical_ids"]["openreview"]
    assert "OrPromptId99" in built["canonical_ids"]["openreview"]
    assert "2024.acl-long.42" in built["canonical_ids"]["acl_anthology"]

    ids = _extract_canonical_ids("See https://openreview.net/forum?id=ForumZ9988 and 2025.emnlp-main.17")
    assert "ForumZ9988" in ids["openreview"]
    assert "2025.emnlp-main.17" in ids["acl_anthology"]

    tex = "% secret comment\n\\newcommand{\\myop}{wasserstein gradient flow}\n\\emph{\\myop} \\cite{ref1}"
    expanded = _strip_and_expand_latex(tex)
    assert "secret comment" not in expanded
    assert "wasserstein gradient flow" in expanded
    assert "\\cite" not in expanded

    filler_simhashes = [
        simhash64_5gram(f"unrelated filler topic number {i} alpha beta gamma") for i in range(320)
    ]
    passage = (
        "Stochastic gradient Langevin dynamics converges rapidly in Wasserstein two distance "
        "under uniform dissipativity and smooth Lipschitz gradient assumptions across nonconvex potentials. "
    ) * 5
    passage = passage[:850]
    target_sh = simhash64_5gram(passage[:500])
    main_idx = {
        "counts": {},
        "file_sha256s": [],
        "canonical_ids": {
            "openreview": ["OrPromptId99"],
            "acl_anthology": ["2024.acl-long.42"],
        },
        "main_titles": [],
        "main_author_surnames": [],
        "prompt_exact_hashes": [sha256_text("exact turn two collision question for multi turn pool")],
        "prompt_en_8grams": [],
        "prompt_zh_12grams": [],
        "prompt_simhashes": [*filler_simhashes, target_sh],
        "prompt_samples_norm": [
            "compute eigenvalues of matrix A = [[4, 1], [1, 3]] using Chebyshev polynomial T_5(x) = 16x^5 - 20x^3 + 5x in Section 2024"
        ],
        "main_prompt_shingles": [
            "en:stochastic gradient langevin dynamics converges rapidly in wasserstein two distance under uniform dissipativity"
        ],
        "main_sympy_exprs": [],
    }

    forge_root = tmp_path / "forge_v3"
    (forge_root / "raw_pool" / "forge_g1_doc_layout").mkdir(parents=True)
    (forge_root / "raw_pool" / "forge_i_pedagogy_abdaal").mkdir(parents=True)

    pad_4500 = ("preface alpha beta gamma delta " * 150)[:4499] + " "
    bad_md = forge_root / "raw_pool" / "forge_g1_doc_layout" / "dual_lic.md"
    bad_md.write_text(
        pad_4500
        + passage
        + "\n本作品采用知识共享署名-非商业性使用-禁止演绎 4.0 (CC BY-NC-ND 4.0) 许可。",
        encoding="utf-8",
    )
    (forge_root / "PROVENANCE.jsonl").write_text(
        json.dumps(
            {
                "schema_version": "lucern.dev_forge_provenance.v1",
                "record_id": "PROV_G1_DUAL",
                "subpool": "forge_g1",
                "source_id": "G1_DUAL",
                "local_relpath": "raw_pool/forge_g1_doc_layout/dual_lic.md",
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
                "openreview_id": "OrPromptId99",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    (forge_root / "raw_pool" / "forge_i_pedagogy_abdaal" / "seeds_640.jsonl").write_text(
        json.dumps(
            {
                "seed_id": "FI_X_LING",
                "topic_prompt": "使用 Chebyshev 多项式 T_5(x) = 16x^5 - 20x^3 + 5x 计算 2024 年题目矩阵 A = [[4, 1], [1, 3]] 的特征值。",
                "state_machine_turns": [{"user_message": "请解释思路"}],
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    try:
        report = run_decontamination_audit(forge_root, main_idx, subpools=("g1", "i"))
    finally:
        get_audit_policy_state().enabled = False

    assert report["status"] == "FAILED"
    assert report["license_violation_count"] >= 1
    codes = {v["code"] for v in report["violations"]}
    assert "REJECT_CANONICAL_ID" in codes
    assert "REJECT_DUAL_LICENSE_PROSE" in codes
    assert "REJECT_CONTENT_SHINGLE_OVERLAP" in codes
    assert any(v.get("reason") == "exact_shingle_containment" for v in report["violations"])
    assert any("simhash_hamming" in v for v in report["violations"])
    assert any("cross_lingual_anchor_jaccard" in str(v.get("reason", "")) for v in report["violations"])


def test_f02_isolation_guard_rejects_holdout_main_and_forge_only_tasks(tmp_path: Path) -> None:
    """isolation_guard blocks holdout/blind, main corpora when disallowed, and forge-only allow_main."""
    forge_root = tmp_path / "forge"
    forge_root.mkdir(parents=True)
    valid_file = forge_root / "train.jsonl"
    valid_file.write_text("{}\n", encoding="utf-8")

    ok = assert_flywheel_source_isolation(
        [valid_file],
        allow_main=False,
        task="forge-g1-layout-arb",
        forge_root=forge_root,
    )
    assert ok["passed"] is True
    assert ok["holdout_hits"] == 0

    for bad_path in (
        r"D:\Lucern-Eval-Corpus-V3-Holdout\item.json",
        r"D:\Lucern-Eval-Corpus-Blind\secret.pdf",
        r"D:\Lucern-Eval-Corpus-V3\data.json",
    ):
        with pytest.raises(HoldoutSecurityError):
            assert_flywheel_source_isolation(
                [bad_path],
                allow_main=True,
                task="retrieval-pareto",
                forge_root=forge_root,
            )

    with pytest.raises(HoldoutSecurityError):
        assert_flywheel_source_isolation(
            [r"D:\Lucern-Eval-Corpus\MANIFEST.json"],
            allow_main=False,
            task="retrieval-pareto",
            forge_root=forge_root,
        )

    for forge_task in ("forge-g1-layout-arb", "forge-i-pedagogy-l4", "v2plus-zh-ocr", "calib-features"):
        with pytest.raises(HoldoutSecurityError):
            assert_flywheel_source_isolation(
                [valid_file],
                allow_main=True,
                task=forge_task,
                forge_root=forge_root,
            )

    outside = tmp_path / "outside.json"
    outside.write_text("{}", encoding="utf-8")
    with pytest.raises(HoldoutSecurityError):
        assert_flywheel_source_isolation(
            [outside],
            allow_main=False,
            task="forge-h1-sym-blind",
            forge_root=forge_root,
        )


def test_f02_colab_runner_redacts_hf_tokens() -> None:
    """colab_gpu/runner.py scrubs hf_* tokens from logs and error strings."""
    secret = "hf_AbCdEfGhIjKlMnOpQrStUvWxYz123456"
    redacted = redact_hf_tokens(f"Auth failed with bearer {secret} on hub")
    assert secret not in redacted
    assert "[REDACTED_HF_TOKEN]" in redacted
    assert redact_hf_tokens("") == ""
    assert is_transient_503("HTTP 503 Service Unavailable") is True
    assert is_transient_503("HTTP 400 Bad Request") is False


def test_f02_common_disk_budget_overflow_raises_and_flags_audit(tmp_path: Path) -> None:
    """assert_disk_budget raises BudgetExceededError and decontamination records REJECT_DISK_BUDGET."""
    forge_root = tmp_path / "budget_forge"
    forge_root.mkdir(parents=True)
    blob = forge_root / "payload.bin"
    blob.write_bytes(b"x" * 256)

    assert assert_disk_budget(forge_root, max_bytes=256) == 256
    with pytest.raises(BudgetExceededError):
        assert_disk_budget(forge_root, max_bytes=128)

    try:
        report = run_decontamination_audit(
            forge_root,
            {"counts": {}, "file_sha256s": [], "canonical_ids": {}},
            subpools=(),
            max_disk_bytes=128,
        )
    finally:
        get_audit_policy_state().enabled = False
    assert report["status"] == "FAILED"
    assert any(v["code"] == "REJECT_DISK_BUDGET" for v in report["violations"])


def test_f02_common_license_policy_violations() -> None:
    """validate_license_policy rejects non-whitelisted SPDX, OpenStax, tier mismatches, and disclaimers."""
    validate_license_policy("MIT", usage_scope="distributable", redistributable=True)

    with pytest.raises(LicensePolicyError):
        validate_license_policy("GPL-3.0", usage_scope="distributable", redistributable=True)

    with pytest.raises(LicensePolicyError):
        validate_license_policy("CC-BY-NC-4.0", usage_scope="local_offline_eval_research_only", redistributable=False)

    with pytest.raises(LicensePolicyError):
        validate_license_policy(
            "CC-BY-4.0",
            usage_scope="distributable",
            redistributable=True,
            source_url="https://openstax.org/books/calculus-1",
        )

    with pytest.raises(LicensePolicyError):
        validate_license_policy(
            "MIT-OCW-CC-BY-NC-SA-4.0",
            usage_scope="distributable",
            redistributable=True,
            source_url="https://ocw.mit.edu/courses/18-06",
        )

    with pytest.raises(LicensePolicyError):
        validate_license_policy(
            "MIT",
            usage_scope="distributable",
            redistributable=True,
            third_party_audio_disclaimer=True,
        )

    with pytest.raises(LicensePolicyError):
        validate_license_policy(
            "MIT",
            usage_scope="distributable",
            redistributable=True,
            transcript_provenance="asr_unverified",
        )
