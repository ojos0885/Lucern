"""Tier 1 Feature Tests — F2: Dev-Forge V3 0-CCU Governance & Static Gates."""

from __future__ import annotations

import ast
import configparser
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys

from deeptutor.api.contracts import export as contracts_export
from deeptutor.api.router_index_fingerprint import validate_router_index

DT_ROOT = Path(__file__).resolve().parents[3]
COLAB_DIR = DT_ROOT / "scripts" / "colab_gpu"


def _ensure_sys_paths() -> None:
    for path_str in (str(DT_ROOT), str(COLAB_DIR)):
        if path_str not in sys.path:
            sys.path.insert(0, path_str)


def _ast_module_imports(file_path: Path, pkg_root: Path) -> tuple[str, list[str]]:
    rel = file_path.relative_to(pkg_root.parent).with_suffix("")
    parts = list(rel.parts)
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    mod_name = ".".join(parts)

    tree = ast.parse(file_path.read_text(encoding="utf-8"), filename=str(file_path))
    targets: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            targets.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            targets.append(node.module)
    return mod_name, targets


def test_check_licenses_script_reports_zero_errors(tmp_path: Path) -> None:
    report_path = tmp_path / "license_report.json"
    proc = subprocess.run(
        [
            sys.executable,
            str(DT_ROOT / "scripts" / "check_licenses.py"),
            "--source-root",
            str(DT_ROOT),
            "--report",
            str(report_path),
        ],
        cwd=str(DT_ROOT),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["errors"] == []
    assert report["counts"]["python"] > 0
    assert report["counts"]["web"] > 0


def test_router_index_and_api_contracts_export_check() -> None:
    validate_router_index(DT_ROOT / "deeptutor" / "api")
    changed = contracts_export.write_contracts(contracts_export.DEFAULT_OUTPUT_DIR, check=True)
    assert changed == [], f"Frontend contract drift detected: {changed}"


def test_dev_forge_apache_whitelist_trpl_mit_and_fa_phys_01() -> None:
    _ensure_sys_paths()
    from scripts.dev_forge.build_distributable_packs import PACK_SPECS
    from scripts.dev_forge.build_forge_a2 import DEFAULT_A2_CATALOG_PATH
    from scripts.dev_forge.common import DISTRIBUTABLE_LICENSE_WHITELIST

    assert {"Apache-2.0", "MIT", "CC-BY-4.0", "CC0-1.0"}.issubset(DISTRIBUTABLE_LICENSE_WHITELIST)

    catalog = json.loads(DEFAULT_A2_CATALOG_PATH.read_text(encoding="utf-8"))
    sources = catalog["sources"]
    source_ids = {s["source_id"] for s in sources}
    assert "FA2_ZH_01" not in source_ids
    assert "FA2_ZH_02" not in source_ids

    phys01 = next(s for s in sources if s["source_id"] == "FA_PHYS_01")
    all_urls = [phys01["source_url"], *phys01.get("fallback_urls", [])]
    assert any("2609.15897" in url for url in all_urls)

    trpl = next(p for p in PACK_SPECS if p["pack_id"] == "trpl-zh-cn-ch1-6")
    assert trpl["license_spdx"] == "MIT"
    assert "KaiserY/trpl-zh-cn" in trpl["source_url"]


def test_decontaminate_d1_to_d9_passes_on_clean_forge_sample(tmp_path: Path) -> None:
    _ensure_sys_paths()
    from scripts.dev_forge.common import derive_seed, sha256_text, utc_now_iso
    from scripts.dev_forge.decontaminate import run_decontamination_audit

    forge_root = tmp_path / "clean_forge"
    (forge_root / "v3" / "raw_pool").mkdir(parents=True)
    (forge_root / "forge_a").mkdir(parents=True)

    sample_file = forge_root / "v3" / "raw_pool" / "clean_note.md"
    sample_text = "Stochastic thermodynamics studies entropy production along single trajectories."
    sample_file.write_text(sample_text, encoding="utf-8")

    prov_record = {
        "record_id": "rec-clean-1",
        "source_id": "SRC_CLEAN_1",
        "subpool": "v2_plus",
        "title": "Stochastic Thermodynamics Primer",
        "authors": ["Alice Example"],
        "license_spdx": "Apache-2.0",
        "usage_scope": "distributable",
        "redistributable": True,
        "source_url": "https://example.org/clean_note.md",
        "local_relpath": "v3/raw_pool/clean_note.md",
        "sha256": sha256_text(sample_text),
        "created_at_utc": utc_now_iso(),
    }
    (forge_root / "PROVENANCE.jsonl").write_text(
        json.dumps(prov_record) + "\n", encoding="utf-8"
    )

    seed_val = derive_seed("a", "clean_q_1")
    query_row = {
        "query_id": "q-clean-1",
        "split": "train",
        "cv_fold": 0,
        "book_group_id": "SRC_CLEAN_1",
        "query_text": "Explain how Jarzynski equality relates free energy difference to non-equilibrium work.",
        "generator": {"seed": seed_val},
    }
    (forge_root / "forge_a" / "queries.jsonl").write_text(
        json.dumps(query_row) + "\n", encoding="utf-8"
    )

    main_index = {
        "schema_version": "lucern.main_blacklist_index.v2",
        "counts": {"main_prompts_indexed": 1},
        "file_sha256s": [],
        "canonical_ids": {},
        "main_titles": ["unrelated linear algebra book"],
        "main_author_surnames": ["strang"],
        "prompt_exact_hashes": [],
        "prompt_en_8grams": [],
        "prompt_zh_12grams": [],
        "prompt_samples_norm": ["unrelated main benchmark question about eigenvalues"],
        "main_prompt_minhash128": [],
        "prompt_simhashes": [],
        "main_prompt_shingles": [],
        "main_prompt_anchors": [],
        "main_sympy_exprs": [],
    }
    report = run_decontamination_audit(
        forge_root,
        main_index,
        subpools=("a", "v2_plus"),
        strict_license=True,
        max_disk_bytes=10 * 1024 * 1024,
    )
    assert report["status"] == "PASSED"
    assert report["license_violation_count"] == 0
    assert report["contamination_violation_count"] == 0
    assert report["holdout_access_count"] == 0
    assert report["violations"] == []


def test_isolation_guard_v3_tasks_pass_clean_forge_inputs(tmp_path: Path) -> None:
    _ensure_sys_paths()
    from scripts.dev_forge.isolation_guard import (
        FORGE_ONLY_FLYWHEEL_TASKS,
        assert_flywheel_source_isolation,
        is_forge_only_flywheel_task,
    )

    v3_tasks = (
        "v2plus-zh-ocr",
        "bookpack-build-v3",
        "forge-g1-layout-arb",
        "forge-h1-table1-mat",
        "forge-i-pedagogy-l4",
        "v3-refine",
    )
    assert set(v3_tasks).issubset(FORGE_ONLY_FLYWHEEL_TASKS)

    forge_root = tmp_path / "forge"
    (forge_root / "v3").mkdir(parents=True)
    clean_input = forge_root / "v3" / "train_shard.jsonl"
    clean_input.write_text('{"id": 1}\n', encoding="utf-8")

    for task in v3_tasks:
        assert is_forge_only_flywheel_task(task) is True
        audit = assert_flywheel_source_isolation(
            [clean_input],
            allow_main=False,
            task=task,
            forge_root=forge_root,
        )
        assert audit["passed"] is True
        assert audit["holdout_hits"] == 0
        assert audit["forge_hits"] == 1


def test_colab_gpu_ledger_v2_budget_board_and_hf_redaction(tmp_path: Path) -> None:
    _ensure_sys_paths()
    import checkpoint as colab_ckpt
    import colab_budget_board
    import runner as colab_runner

    assert colab_ckpt.LEDGER_SCHEMA_VERSION == "lucern.colab_ledger.v2"

    ckpt_file = tmp_path / "ckpt.jsonl"
    store = colab_ckpt.CheckpointStore(
        ckpt_file,
        evaluation_id="eval-1",
        archive_sha256="a" * 64,
        model_revision="rev-1",
        task="forge-i-pedagogy-l4",
        split="dev",
    )
    appended = store.append_batch(
        [{"item_id": "item-1", "payload": {"score": 0.95}, "session_id": "s1", "history_pair": [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "ok"}]}]
    )
    assert appended == 1
    rows, histories = store.load_existing()
    assert rows["item-1"]["score"] == 0.95
    assert len(histories["s1"]) == 2

    slot_dir = colab_ckpt.ledger_slot_dir(
        tmp_path / "ledger",
        wave_id="w1",
        corpus_set="forge",
        round_name="dev",
        task="forge-i-pedagogy-l4",
    )
    begin = colab_ckpt.verify_and_begin_dispatch(
        slot_dir,
        round_name="dev",
        session="sess-1",
        evaluation_id="eval-1",
        archive_sha256="a" * 64,
        git_rev="abc123",
        model_revisions={"base": "rev-1"},
        account_alias="acct-a",
        ccu_before=100.0,
    )
    assert begin["state"] == "RUNNING"
    fin = colab_ckpt.finalize_dispatch(slot_dir, session="sess-1", completed=True, ccu_after=97.5)
    assert fin["state"] == "COMPLETED_UNSCORED"
    assert fin["ccu_summary"]["total_ccu_delta"] == 2.5
    sealed = colab_ckpt.seal_scored_slot(slot_dir, score_report_sha256="b" * 64)
    assert sealed["state"] == "SCORED_SEALED"

    reg_path = tmp_path / ".colab_accounts_registry.json"
    reg_path.write_text(
        json.dumps(
            {
                "accounts": [
                    {"account_alias": "late", "expires_at_utc": "2026-12-30T00:00:00Z", "nominal_ccu": 80.0},
                    {"account_alias": "soon", "expires_at_utc": "2026-12-10T00:00:00Z", "nominal_ccu": 50.0},
                ]
            }
        ),
        encoding="utf-8",
    )
    board = colab_budget_board.build_budget_board(
        reg_path, now_utc=datetime(2026, 12, 1, tzinfo=timezone.utc)
    )
    assert [a["account_alias"] for a in board["accounts"]] == ["soon", "late"]
    assert len(board["warnings"]) == 1
    assert board["warnings"][0]["account_alias"] == "soon"

    redacted = colab_runner.redact_hf_tokens("Auth error with token hf_AbCdEfGhIjKlMnOpQrStUvWxYz123456")
    assert "hf_AbCdEf" not in redacted
    assert "[REDACTED_HF_TOKEN]" in redacted


def test_importlinter_contracts_ast_purity_and_zero_notes_reading_cycle() -> None:
    cfg = configparser.ConfigParser()
    cfg.read(DT_ROOT / ".importlinter", encoding="utf-8")
    assert cfg.has_section("importlinter:contract:core-purity")
    assert cfg.has_section("importlinter:contract:pdf-libraries")

    pkg_root = DT_ROOT / "deeptutor"
    forbidden_core = ("deeptutor.app", "deeptutor.api", "deeptutor.runtime", "deeptutor.services")
    core_violations: list[str] = []
    for py_file in sorted((pkg_root / "core").rglob("*.py")):
        mod_name, targets = _ast_module_imports(py_file, pkg_root)
        for target in targets:
            if target in forbidden_core or target.startswith(tuple(f"{p}." for p in forbidden_core)):
                core_violations.append(f"{mod_name} -> {target}")
    assert not core_violations

    notes_to_rd: list[str] = []
    rd_to_notes: list[str] = []
    for py_file in sorted((pkg_root / "notes").rglob("*.py")):
        mod_name, targets = _ast_module_imports(py_file, pkg_root)
        notes_to_rd.extend(f"{mod_name} -> {t}" for t in targets if t == "deeptutor.reading" or t.startswith("deeptutor.reading."))
    for py_file in sorted((pkg_root / "reading").rglob("*.py")):
        mod_name, targets = _ast_module_imports(py_file, pkg_root)
        rd_to_notes.extend(f"{mod_name} -> {t}" for t in targets if t == "deeptutor.notes" or t.startswith("deeptutor.notes."))
    assert not (notes_to_rd and rd_to_notes), f"notes <-> reading cycle: {notes_to_rd} | {rd_to_notes}"
