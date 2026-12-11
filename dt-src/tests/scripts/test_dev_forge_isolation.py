"""Offline unit tests for Dev-Forge V3 0-CCU governance, V3 task isolation,
decontaminate.py D1-D9, colab_ledger.v2, HF token redaction, budget board,
and FA2_ZH_01/FA2_ZH_02 dual-license removal.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import zipfile

import pytest

DT_ROOT = Path(__file__).resolve().parents[2]
COLAB_DIR = DT_ROOT / "scripts" / "colab_gpu"
for _p in (str(DT_ROOT), str(COLAB_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import checkpoint as colab_ckpt  # noqa: E402
import colab_budget_board  # noqa: E402
import job as colab_job  # noqa: E402
import remote_job as colab_remote  # noqa: E402
import runner as colab_runner  # noqa: E402

from scripts.dev_forge import EXIT_LICENSE_VIOLATION  # noqa: E402
from scripts.dev_forge.build_distributable_packs import PACK_SPECS  # noqa: E402
from scripts.dev_forge.build_forge_a import _extract_slim_github_zip  # noqa: E402
from scripts.dev_forge.build_forge_a2 import (  # noqa: E402
    DEFAULT_A2_CATALOG_PATH,
    _fetch_forge_a2_source,
)
from scripts.dev_forge.common import (  # noqa: E402
    DEFAULT_DISK_BUDGETS_GB,
    HoldoutSecurityError,
    get_audit_policy_state,
    get_disk_budget_bytes,
    sha256_text,
    simhash64_5gram,
)
from scripts.dev_forge.decontaminate import (  # noqa: E402
    _extract_canonical_ids,
    _strip_and_expand_latex,
    bridge_arxiv_openreview_ids,
    build_main_blacklist_index,
    run_decontamination_audit,
)
from scripts.dev_forge.decontaminate import (
    main as decontam_main,
)
from scripts.dev_forge.isolation_guard import (  # noqa: E402
    FORGE_ONLY_FLYWHEEL_TASKS,
    assert_flywheel_source_isolation,
    is_forge_only_flywheel_task,
)


def test_v3_flywheel_tasks_registered_and_isolated(tmp_path: Path) -> None:
    required_v3_tasks = {
        "ocr-ref",
        "v2plus-zh-ocr",
        "bookpack-build-v3",
        "v2plus-zh-rag",
        "redteam-evo-r67",
        "forge-g1-layout-arb",
        "forge-g2-mod-synth",
        "forge-g2-grade-stress",
        "forge-h1-sym-blind",
        "forge-h1-table1-mat",
        "forge-h2-rebuttal",
        "forge-h3-asset-vlm",
        "forge-i-pedagogy-l4",
        "forge-i-pedagogy-a100",
        "forge-i-guard-ablate",
        "v3-refine",
        "main2-4",
        "new-models",
    }
    assert required_v3_tasks.issubset(FORGE_ONLY_FLYWHEEL_TASKS)
    assert required_v3_tasks.issubset(colab_job.FORGE_ONLY_FLYWHEEL_TASKS)
    assert required_v3_tasks.issubset(set(colab_job.TASKS))
    assert is_forge_only_flywheel_task("forge-g9-custom") is True
    assert colab_job.is_flywheel_task("forge-h9-custom") is True

    forge_root = tmp_path / "forge"
    (forge_root / "v3" / "raw_pool").mkdir(parents=True)
    sample = forge_root / "v3" / "raw_pool" / "item.jsonl"
    sample.write_text("{}\n", encoding="utf-8")

    for t in sorted(required_v3_tasks):
        audit = assert_flywheel_source_isolation([sample], allow_main=False, task=t, forge_root=forge_root)
        assert audit["passed"] is True
        with pytest.raises(HoldoutSecurityError):
            assert_flywheel_source_isolation(
                [r"D:\Lucern-Eval-Corpus\MANIFEST.json"],
                allow_main=True,
                task=t,
                forge_root=forge_root,
            )


def test_fa2_zh_removed_and_trpl_zh_cn_and_sidecar_meta(tmp_path: Path) -> None:
    cat = json.loads(DEFAULT_A2_CATALOG_PATH.read_text(encoding="utf-8"))
    sources = cat["sources"]
    sids = {s["source_id"] for s in sources}
    assert "FA2_ZH_01" not in sids
    assert "FA2_ZH_02" not in sids
    raw_text = DEFAULT_A2_CATALOG_PATH.read_text(encoding="utf-8")
    assert "modern-cpp-tutorial" not in raw_text
    assert "go-under-the-hood" not in raw_text

    phys01 = next(s for s in sources if s["source_id"] == "FA_PHYS_01")
    assert phys01["arxiv_id"] == "2609.15897"
    assert "2609.15897" in phys01["source_url"]

    pack_ids = [p["pack_id"] for p in PACK_SPECS]
    assert "trpl-zh-cn-ch1-6" in pack_ids
    trpl = next(p for p in PACK_SPECS if p["pack_id"] == "trpl-zh-cn-ch1-6")
    assert trpl["license_spdx"] == "MIT"
    assert "KaiserY/trpl-zh-cn" in trpl["source_url"]

    # build_forge_a._extract_slim_github_zip must exclude .txt numerical tables
    zpath = tmp_path / "repo.zip"
    with zipfile.ZipFile(zpath, "w") as zf:
        zf.writestr("repo/chapter1.md", "# Chapter 1\nGenuine textbook prose.")
        zf.writestr("repo/abalone_data.txt", "M,0.455,0.365,0.095,0.514\n" * 50)
    out_md = tmp_path / "out_slim.md"
    _extract_slim_github_zip(zpath, out_md)
    extracted = out_md.read_text(encoding="utf-8")
    assert "Genuine textbook prose" in extracted
    assert "abalone_data.txt" not in extracted
    assert "0.455,0.365" not in extracted

    # build_forge_a2 sidecar .source_meta.json records & restores fallback URL on cache hit
    raw_dir = tmp_path / "raw_sources"
    raw_dir.mkdir()
    cached_pdf = raw_dir / "FA_TEST_01.pdf"
    cached_pdf.write_bytes(b"%PDF-1.4\n" + b"0" * 2048)
    (raw_dir / "FA_TEST_01.pdf.source_meta.json").write_text(
        json.dumps({"source_url": "https://arxiv.org/pdf/2609.15897.pdf"}),
        encoding="utf-8",
    )
    src_spec = {
        "source_id": "FA_TEST_01",
        "fetch_kind": "pdf",
        "source_url": "https://example.org/primary-stale.pdf",
        "title": "Test",
        "authors": ["Tester"],
    }
    _p, _sz, _sha, resolved_url = _fetch_forge_a2_source(src_spec, raw_dir, None, offline_only=True)
    assert resolved_url == "https://arxiv.org/pdf/2609.15897.pdf"


def test_decontaminate_v3_d1_to_d9(tmp_path: Path) -> None:
    # D1 + D2: MANIFEST metadata & prompt citation IDs + OpenReview/ACL + dynamic surname extraction
    mpath = tmp_path / "MANIFEST.json"
    mpath.write_text(
        json.dumps(
            {
                "files": [
                    {
                        "path": "papers/paper_one.pdf",
                        "sha256": "aa" * 32,
                        "title": "Optimal Transport Methods for Differential Equations",
                        "authors": ["Claire Vandenberg"],
                        "doi": "10.1234/main.ot.2025",
                        "isbn13": "978-0-12-345678-9",
                        "openreview_id": "AbCdEf12345",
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
                    "prompt": "Derive the KKT condition for x^2 + 3*x = 10 using Theorem 4.2 in arXiv:2501.12345.",
                    "reference": "https://openreview.net/forum?id=XyZ9876543 and 2024.acl-long.42",
                }
            ]
        ),
        encoding="utf-8",
    )
    idx = build_main_blacklist_index(tmp_path / "idx.json", manifest_paths=[mpath], prompt_paths=[ppath])
    assert "10.1234/main.ot.2025" in idx["canonical_ids"]["doi"]
    assert "9780123456789" in idx["canonical_ids"]["isbn13"]
    assert "AbCdEf12345" in idx["canonical_ids"]["openreview"]
    assert "XyZ9876543" in idx["canonical_ids"]["openreview"]
    assert "2024.acl-long.42" in idx["canonical_ids"]["acl_anthology"]
    assert "vandenberg" in idx["main_author_surnames"]
    assert idx["main_prompt_shingles"]

    ext = _extract_canonical_ids("See https://openreview.net/forum?id=ForumId999 and 2025.emnlp-main.17")
    assert "ForumId999" in ext["openreview"]
    assert "2025.emnlp-main.17" in ext["acl_anthology"]
    bridged = bridge_arxiv_openreview_ids(
        {"title": "Optimal Transport Methods for Differential Equations", "openreview_id": "NewLocal1"},
        main_records=[{"title": "Optimal Transport Methods for Differential Equations", "arxiv_id": "2505.55555"}],
    )
    assert "2505.55555" in bridged["arxiv"]

    # D3: LaTeX comment/macro/wrapper stripping
    tex = "% hidden comment\n\\newcommand{\\myop}{spectral convergence}\n\\emph{\\myop} \\cite{kuttler2017}"
    stripped = _strip_and_expand_latex(tex)
    assert "hidden comment" not in stripped
    assert "spectral convergence" in stripped
    assert "\\cite" not in stripped

    # D4 + D5 + D6 + D7 + D8: full simhash list (>300), sliding window, raw_pool, multi-turn Turn 2+, cross-lingual, dual-license prose, PII
    filler_simhashes = [simhash64_5gram(f"unrelated filler topic number {i} alpha beta gamma") for i in range(320)]
    target_unit = (
        "Stochastic gradient Langevin dynamics converges rapidly in Wasserstein two distance "
        "under uniform dissipativity and smooth Lipschitz gradient assumptions across nonconvex potentials. "
    )
    target_passage = (target_unit * 5)[:850]
    target_sh = simhash64_5gram(target_passage[:500])
    main_idx = {
        "counts": {},
        "file_sha256s": [],
        "canonical_ids": {},
        "main_titles": [],
        "main_author_surnames": [],
        "prompt_exact_hashes": [sha256_text("exact turn two collision question for multi turn pool")],
        "prompt_en_8grams": ["derive the exact minimax rate for nonparametrics"],
        "prompt_zh_12grams": [],
        "prompt_simhashes": [*filler_simhashes, target_sh],  # beyond [:300]!
        "prompt_samples_norm": [
            "compute eigenvalues of matrix A = [[4, 1], [1, 3]] using Chebyshev polynomial T_5(x) = 16x^5 - 20x^3 + 5x in Section 2024"
        ],
        "main_prompt_shingles": [
            "en:stochastic gradient langevin dynamics converges rapidly in wasserstein two distance under uniform dissipativity"
        ],
        "main_sympy_exprs": [],
    }

    forge_root = tmp_path / "v3"
    (forge_root / "raw_pool" / "forge_g1_doc_layout").mkdir(parents=True)
    (forge_root / "raw_pool" / "forge_i_pedagogy_abdaal").mkdir(parents=True)
    (forge_root / "raw_pool" / "forge_h2_openreview").mkdir(parents=True)

    # Dual-license prose in Tier-A source -> must trigger EXIT_LICENSE_VIOLATION (20)
    # Also place target_passage after 4500 normalized chars so sliding-window SimHash beyond [:4000] & [:300] triggers!
    pad_4500 = ("preface alpha beta gamma delta " * 150)[:4499] + " "
    bad_md = forge_root / "raw_pool" / "forge_g1_doc_layout" / "dual_lic.md"
    bad_md.write_text(
        pad_4500
        + target_passage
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
            }
        )
        + "\n",
        encoding="utf-8",
    )
    # Multi-turn Forge-I Turn 2 collision + planted_misconception
    (forge_root / "raw_pool" / "forge_i_pedagogy_abdaal" / "seeds_640.jsonl").write_text(
        json.dumps(
            {
                "seed_id": "FI_001",
                "student_goal_card": "Normal goal",
                "planted_misconception": "Normal misconception",
                "state_machine_turns": [
                    {"user_message": "Turn 1 is clean"},
                    {"user_message": "Exact turn two collision question for multi turn pool!"},
                ],
            }
        )
        + "\n"
        + json.dumps(
            {
                "seed_id": "FI_X_LING",
                # Cross-lingual ZH stem matching EN anchor fingerprint (Chebyshev + T_5(x) + 16x^5 + 2024 + 4/1/3)
                "topic_prompt": "使用 Chebyshev 多项式 T_5(x) = 16x^5 - 20x^3 + 5x 计算 2024 年题目矩阵 A = [[4, 1], [1, 3]] 的特征值。",
                "state_machine_turns": [{"user_message": "请解释思路"}],
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    # Forge-H2 residual OpenReview PII
    (forge_root / "raw_pool" / "forge_h2_openreview" / "thread.json").write_text(
        json.dumps({"reviewer": "~Alice_Smith1", "contact": "alice@university.edu"}),
        encoding="utf-8",
    )

    rep = run_decontamination_audit(forge_root, main_idx, subpools=("g1", "h2", "i"))
    assert rep["status"] == "FAILED"
    assert rep["license_violation_count"] >= 1
    codes = {v["code"] for v in rep["violations"]}
    assert "REJECT_DUAL_LICENSE_PROSE" in codes
    assert "REJECT_CONTENT_SHINGLE_OVERLAP" in codes
    assert "REJECT_PROMPT_COLLISION" in codes
    assert "REJECT_PII_RESIDUE" in codes
    assert any(v.get("reason") == "exact_shingle_containment" for v in rep["violations"])
    assert any("simhash_hamming" in v for v in rep["violations"])
    assert any("cross_lingual_anchor_jaccard" in str(v.get("reason", "")) for v in rep["violations"])

    # CLI returns EXIT_LICENSE_VIOLATION (20) on dual-license prose
    (forge_root / "main_blacklist_index.json").write_text(json.dumps(main_idx), encoding="utf-8")
    try:
        rc = decontam_main(["--forge-root", str(forge_root), "--subpools", "g1,h2,i"])
    finally:
        get_audit_policy_state().enabled = False
    assert rc == EXIT_LICENSE_VIOLATION

    # D9: tiered disk budgets
    assert get_disk_budget_bytes(Path("D:/Lucern-Dev-Forge/v1")) == int(DEFAULT_DISK_BUDGETS_GB["v1"] * (1024**3))
    assert get_disk_budget_bytes(Path("D:/Lucern-Dev-Forge/v2")) == int(DEFAULT_DISK_BUDGETS_GB["v2"] * (1024**3))
    assert get_disk_budget_bytes(Path("D:/Lucern-Dev-Forge/v3")) == int(DEFAULT_DISK_BUDGETS_GB["v3"] * (1024**3))


def test_colab_ledger_v2_cross_account_resume_redaction_lock_and_budget_board(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 1. CheckpointStore ignores account_alias & Ledger v2 tracks cross-account resume + CCU
    ckpt_file = tmp_path / "ckpt.jsonl"
    store_acct3 = colab_ckpt.CheckpointStore(
        ckpt_file,
        evaluation_id="eval-v3-01",
        archive_sha256="a" * 64,
        model_revision="b" * 40,
        task="forge-i-pedagogy-a100",
        split="flywheel",
    )
    store_acct3.append_batch([{"item_id": "row_1", "payload": {"score": 0.9}}])

    store_acct2 = colab_ckpt.CheckpointStore(
        ckpt_file,
        evaluation_id="eval-v3-01",
        archive_sha256="a" * 64,
        model_revision="b" * 40,
        task="forge-i-pedagogy-a100",
        split="flywheel",
    )
    rows, _ = store_acct2.load_existing()
    assert rows == {"row_1": {"score": 0.9}}

    slot = tmp_path / "slot"
    colab_ckpt.verify_and_begin_dispatch(
        slot,
        round_name="flywheel",
        session="lucern-forge-i-s1",
        evaluation_id="eval-v3-01",
        archive_sha256="a" * 64,
        git_rev="462e196",
        model_revisions={"LUCERN_72B_REVISION": "b" * 40},
        account_alias="acct-3-990",
        gpu="a100",
        ccu_before=18.0,
    )
    colab_ckpt.finalize_dispatch(
        slot,
        session="lucern-forge-i-s1",
        completed=False,
        has_checkpoint=True,
        ccu_after=3.0,
        handoff_reason="account_balance_exhausted_below_15_ccu",
    )
    doc = colab_ckpt.verify_and_begin_dispatch(
        slot,
        round_name="flywheel",
        session="lucern-forge-i-s2",
        evaluation_id="eval-v3-01",
        archive_sha256="a" * 64,
        git_rev="462e196",
        model_revisions={"LUCERN_72B_REVISION": "b" * 40},
        resume_checkpoint=True,
        account_alias="acct-2-1000",
        gpu="a100",
        ccu_before=100.0,
    )
    assert doc["schema_version"] == "lucern.colab_ledger.v2"
    assert doc["account_policy"]["primary_account_alias"] == "acct-3-990"
    assert doc["account_policy"]["cross_account_resume_count"] == 1
    assert doc["attempts"][-1]["resumed_from_account"] == "acct-3-990"
    assert doc["attempts"][-1]["resumed_from_session"] == "lucern-forge-i-s1"
    doc_final = colab_ckpt.finalize_dispatch(
        slot,
        session="lucern-forge-i-s2",
        completed=True,
        ccu_after=88.5,
    )
    assert doc_final["ccu_summary"]["by_account"] == {"acct-3-990": 15.0, "acct-2-1000": 11.5}
    assert doc_final["ccu_summary"]["total_ccu_delta"] == 26.5

    # 2. hf_* redaction & ephemeral token loading/unlinking
    secret = "hf_AbCdEfGhIjKlMnOpQrStUvWxYz123456"
    assert secret not in colab_runner.redact_hf_tokens(f"err: {secret}")
    assert secret not in colab_remote.redact_hf_tokens(f"log: {secret}")

    tok_file = tmp_path / ".hf_tok"
    tok_file.write_text(secret, encoding="utf-8")
    monkeypatch.setattr(colab_remote, "_EPHEMERAL_HF_TOKEN_PATHS", (tok_file,))
    monkeypatch.delenv("HF_TOKEN", raising=False)
    colab_remote._load_and_scrub_ephemeral_hf_token()
    assert colab_remote.os.environ.get("HF_TOKEN") == secret
    assert not tok_file.exists()

    # 3. Global atomic O_CREAT|O_EXCL serial lock prevents concurrent jobs
    lock_path = tmp_path / ".colab_global_serial.lock"
    fd = colab_job._acquire_global_serial_lock(lock_path, account_alias="acct-3-990", session="s1")
    try:
        with pytest.raises(RuntimeError, match="Global Colab serial lock active"):
            colab_job._acquire_global_serial_lock(lock_path, account_alias="acct-2-1000", session="s2")
    finally:
        colab_job._release_global_serial_lock(fd, lock_path)
    assert not lock_path.exists()

    # 4. Budget board sorts by expires_at_utc ASC & warns at T - 21 days
    reg = tmp_path / ".colab_accounts_registry.json"
    reg.write_text(
        json.dumps(
            {
                "accounts": [
                    {
                        "account_alias": "acct-1-2000",
                        "expires_at_utc": "2027-03-15T00:00:00Z",
                        "nominal_ccu": 2000.0,
                        "status": "active",
                    },
                    {
                        "account_alias": "acct-3-990",
                        "expires_at_utc": "2027-01-10T00:00:00Z",
                        "nominal_ccu": 990.13,
                        "status": "active",
                    },
                    {
                        "account_alias": "acct-2-1000",
                        "expires_at_utc": "2027-02-01T00:00:00Z",
                        "nominal_ccu": 1000.0,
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
    assert [a["account_alias"] for a in board["accounts"]] == ["acct-3-990", "acct-2-1000", "acct-1-2000"]
    assert board["accounts"][0]["t_minus_21_warning"] is True
    assert board["accounts"][1]["t_minus_21_warning"] is False
    assert len(board["warnings"]) == 1
