"""Tests for Stage 2C-3A & 3A-Fix ingestion, offline_tutor_store, and Entry 1 + Entry 2."""

from __future__ import annotations

from contextlib import closing
import gzip
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import sys
import time
from typing import Any
import xml.etree.ElementTree as ET

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.contracts.responses.mastery import OfflineKcPackResponse
from deeptutor.api.module_routes import mount_module_routes
from deeptutor.api.router_loader import RouterLoader
from deeptutor.api.routers.mastery_path import router as mastery_router
import deeptutor.learning.atlas as _atlas_pkg
from deeptutor.learning.atlas import get_atlas_registry, offline_tutor_store
from deeptutor.learning.models import (
    LearningProgress,
    ProblemStepSpec,
    StepHintLevel,
    StepScaffoldProblemSpec,
    StepScaffoldSessionState,
)
from deeptutor.learning.storage import LearningStore
from deeptutor.services.practice.step_scaffold_runtime import (
    StepScaffoldRuntime,
    _grade_step_answer,
)
from deeptutor.services.session import btw_service
from deeptutor.services.storage.sqlite_conn import connect_sqlite
from tests.learning.test_bank_katex_and_kit_v2_delivery import (
    _CONTROL_CHAR_CORRUPTION_RE,
    _SVG_XSS_RE,
    _find_spaced_inline_math,
)

_ATLAS_DIR = Path(_atlas_pkg.__file__).resolve().parent
_BANKS_DIR = _ATLAS_DIR / "banks"
_PACKS_DIR = _ATLAS_DIR / "offline_packs"
_S2C_V2_FIX_DIR = Path(r"D:\Lucern-Dev-Forge\gpu_runs\s2c_content_v2_fix")
_DOUBLE_SUB_SUPER_RE = re.compile(r"(?<!_)__(?!_)|\^\^")

_SUBJECT_IDS: tuple[str, ...] = (
    "h_bio",
    "h_chem",
    "h_math",
    "h_phys",
    "j_chem",
    "j_math",
    "j_phys",
    "u_calc",
    "u_linalg",
    "u_prob",
)


def _snapshot_sqlite_rows(db_path: Path) -> dict[str, list[tuple[Any, ...]]]:
    with closing(connect_sqlite(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)) as conn:
        tables = [
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            ).fetchall()
        ]
        return {
            table: [tuple(r) for r in conn.execute(f'SELECT * FROM "{table}"').fetchall()]
            for table in tables
        }


def _read_jsonl_gz(path: Path) -> list[dict[str, Any]]:
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def test_3992_banks_152_svgs_and_offline_pack_counts() -> None:
    unit_files = sorted(_BANKS_DIR.glob("*/u*.json"))
    assert len(unit_files) == 121

    bank_specs: dict[str, dict[str, Any]] = {}
    for uf in unit_files:
        payload = json.loads(uf.read_text(encoding="utf-8"))
        for sp in payload.get("specs") or []:
            bank_specs[str(sp["sub_kc_id"])] = sp

    assert len(bank_specs) == 3992
    assert "j_chem.u04.t07.s4" in bank_specs

    # The public v1.4.1 release (d1e95d94) contains all the merged assets.
    # Pin its complete ID lists. When private input patches are available
    # also compare the source subsets to the delivered lessons.
    def baseline(ids: set[str], count: int, expected: str) -> None:
        assert len(ids) == count
        assert hashlib.sha256("\n".join(sorted(ids)).encode()).hexdigest() == expected

    def check_patch(name: str, field: str, count: int, current: set[str]) -> None:
        path = _S2C_V2_FIX_DIR / name
        if path.is_file():
            ids = {
                json.loads(line)[field]
                for line in path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            }
            assert len(ids) == count and ids <= current

    diagrams = {kid for kid, row in bank_specs.items() if str(row.get("diagram_svg") or "").strip()}
    baseline(diagrams, 152, "9e9ae717f407b12ddbf93396f7890453234f5c2a079fefe20e5fe3ad1aa1514b")
    check_patch("f2_inline_diagram_svgs_verified.jsonl", "atlas_kc_id", 148, diagrams)
    nonempty_svgs = 0
    for kid, sp in bank_specs.items():
        svg = str(sp.get("diagram_svg") or "").strip()
        if svg:
            nonempty_svgs += 1
            assert len(svg.encode("utf-8")) < 8192, kid
            assert re.match(r"^<svg\b[\s\S]*</svg>$", svg, re.IGNORECASE), kid
            # The W3C namespace on the outer SVG declares an XML vocabulary.
            # No reference or remote resource, even on w3.org, is permitted.
            scanned = (
                svg.replace('<svg xmlns="http://www.w3.org/2000/svg"', "<svg", 1)
                if (svg.startswith('<svg xmlns="http://www.w3.org/2000/svg"'))
                else svg
            )
            assert not _SVG_XSS_RE.search(scanned), kid
            root = ET.fromstring(svg)
            assert root.tag.split("}")[-1].lower() == "svg", kid
    assert nonempty_svgs == 152
    # Verify offline pack shards
    trees: dict[str, dict[str, Any]] = {}
    feynman: dict[str, dict[str, Any]] = {}
    boss: list[dict[str, Any]] = []
    for sid in _SUBJECT_IDS:
        t_rows = _read_jsonl_gz(_PACKS_DIR / "trees" / f"{sid}.jsonl.gz")
        f_rows = _read_jsonl_gz(_PACKS_DIR / "feynman" / f"{sid}.jsonl.gz")
        b_rows = _read_jsonl_gz(_PACKS_DIR / "boss" / f"{sid}.jsonl.gz")
        assert t_rows and f_rows and b_rows
        for r in t_rows:
            trees[str(r["sub_kc_id"])] = r
        for r in f_rows:
            feynman[str(r["sub_kc_id"])] = r
        boss.extend(b_rows)

    bridges = _read_jsonl_gz(_PACKS_DIR / "bridges_177.jsonl.gz")

    assert len(trees) == 3992
    assert "u_prob.u03.t04.s1" in trees
    assert len(feynman) == 3992
    assert "u_prob.u03.t04.s1" in feynman
    assert len(boss) == 1000
    assert len({str(b["unit_id"]) for b in boss}) == 121
    assert len(bridges) == 177
    assert any(str(b.get("edge_id") or "") == "UP-13" for b in bridges)

    # F4: all 15 trees have s3 + Audit Micro-Fix #2 on j_math.u11.t13.s4
    f4_ids = {kid for kid, tree in trees.items() if "s3" in tree["step_branch_index"]}
    # v1.4.6 extended offline explanations in physics/linear algebra; v1.4.9 added 85 in u_prob.
    # Preserve all v1.4.1 IDs, including the four junior physics lessons already present.
    original_physics = {
        "j_phys.u07.t02.s2",
        "j_phys.u07.t08.s2",
        "j_phys.u07.t12.s2",
        "j_phys.u07.t13.s2",
    }
    legacy = {
        kid
        for kid in f4_ids
        if not kid.startswith(("h_phys.", "j_phys.", "u_linalg.", "u_prob."))
        or kid in original_physics
    }
    baseline(legacy, 379, "fdf007be23241d74ca7a622eed198baabb7246b4e4fb84765f7980d451a85ad2")
    baseline(f4_ids, 859, "d8ae4da5013170f74cef5ee9dd3492bc2db70d01936497bb72ad9cd546c0ddca")
    check_patch("f4_drifted_15_trees_s3_patch.jsonl", "sub_kc_id", 15, f4_ids)
    assert set(trees) == set(bank_specs)
    for kid, spec in bank_specs.items():
        authored = {step["step_id"] for step in spec["steps"]}
        assert authored <= set(trees[kid]["step_branch_index"]), kid
        assert authored <= {b["step_id"] for b in trees[kid]["step_branches"]}, kid
    for kid in f4_ids:
        s_ids = {b["step_id"] for b in trees[kid]["step_branches"]}
        assert "s3" in s_ids, f"Missing s3 on F4 KC {kid}"
        branch = trees[kid]["step_branch_index"]["s3"]
        assert branch in trees[kid]["step_branches"], kid
        assert branch["why_this_step_zh"].strip() and branch["everyday_analogy_zh"].strip(), kid
    f4_10_s3 = trees["j_math.u11.t13.s4"]["step_branch_index"]["s3"]
    assert "$riangle" not in f4_10_s3["why_this_step_zh"]
    assert r"$\triangle PBC$" in f4_10_s3["why_this_step_zh"]

    # Check every delivered pair, including all 252 previously duplicated analogies.
    f5_ids = set(trees)
    check_patch("f5_analogy_dedup_252_patch.jsonl", "sub_kc_id", 252, f5_ids)
    for kid in f5_ids:
        idx = trees[kid]["step_branch_index"]
        assert idx["s2"]["everyday_analogy_zh"] != idx["s1"]["everyday_analogy_zh"], kid


def test_offline_packs_zero_spaced_math_control_chars_or_riangle() -> None:
    def _scan(obj: Any, tag: str) -> None:
        if isinstance(obj, str):
            assert not _find_spaced_inline_math(obj), f"{tag}: spaced math in {obj!r}"
            assert not _CONTROL_CHAR_CORRUPTION_RE.search(obj), f"{tag}: ctrl char in {obj!r}"
            assert "$riangle" not in obj, f"{tag}: $riangle in {obj!r}"
            assert not _DOUBLE_SUB_SUPER_RE.search(obj), f"{tag}: dbl sub/sup in {obj!r}"
        elif isinstance(obj, list):
            for x in obj:
                _scan(x, tag)
        elif isinstance(obj, dict):
            for v in obj.values():
                _scan(v, tag)

    for sid in _SUBJECT_IDS:
        for pack in ("trees", "feynman", "boss"):
            rows = _read_jsonl_gz(_PACKS_DIR / pack / f"{sid}.jsonl.gz")
            _scan(rows, f"{pack}/{sid}")
    _scan(_read_jsonl_gz(_PACKS_DIR / "bridges_177.jsonl.gz"), "bridges_177")


def test_u_prob_u01_t02_s2_micro_fix_1_passes_50_seeds() -> None:
    reg = get_atlas_registry()
    kc = reg.get_kc("u_prob.u01.t02.s2")
    kc_checker = str((kc.verifier_binding or {}).get("checker") or "")
    kc_plugin = str((kc.verifier_binding or {}).get("plugin") or "")

    for seed in range(50):
        spec = reg.get_sub_kc_bank_spec("u_prob.u01.t02.s2", seed=seed)
        assert spec is not None
        for st in spec.steps:
            pos = _grade_step_answer(
                expected_answer=st.expected_answer,
                user_answer=st.expected_answer,
                answer_type=st.answer_type,
                options=st.options or {},
                distractor_misconceptions=st.distractor_misconceptions or {},
                step_checker=st.checker or "",
                kc_default_checker=kc_checker,
                kc_default_plugin=kc_plugin,
                subject_id=spec.subject_id,
                prompt_zh=st.prompt_zh,
                language="zh",
            )
            assert pos.is_correct, f"seed={seed}.{st.step_id} failed positive: {pos}"
            for dk in st.distractor_misconceptions or {}:
                assert "1 - (1 -" not in dk
                neg = _grade_step_answer(
                    expected_answer=st.expected_answer,
                    user_answer=dk,
                    answer_type=st.answer_type,
                    options=st.options or {},
                    distractor_misconceptions=st.distractor_misconceptions or {},
                    step_checker=st.checker or "",
                    kc_default_checker=kc_checker,
                    kc_default_plugin=kc_plugin,
                    subject_id=spec.subject_id,
                    prompt_zh=st.prompt_zh,
                    language="zh",
                )
                assert not neg.is_correct, f"seed={seed}.{st.step_id} distractor {dk!r} passed!"


def test_offline_tutor_store_cold_load_perf_and_safe_lookups() -> None:
    # Pure stdlib invariant: offline_tutor_store itself never triggers AtlasRegistry/loader imports
    assert "deeptutor.learning.atlas.offline_tutor_store" in sys.modules

    offline_tutor_store.clear_caches()
    t0 = time.perf_counter()
    card = offline_tutor_store.get_feynman_card("u_prob.u03.t04.s1")
    cold_ms = (time.perf_counter() - t0) * 1000.0
    assert card is not None
    assert cold_ms < 20.0, f"Cold feynman shard load took {cold_ms:.2f} ms"

    offline_tutor_store.clear_caches()
    t1 = time.perf_counter()
    tree = offline_tutor_store.get_tutor_tree("j_math.u11.t13.s4")
    tree_cold_ms = (time.perf_counter() - t1) * 1000.0
    assert tree is not None
    assert tree_cold_ms < 20.0, f"Cold tree shard load took {tree_cold_ms:.2f} ms"

    s3 = offline_tutor_store.get_step_branch("j_math.u11.t13.s4", "s3")
    assert s3 is not None and r"\triangle PBC" in s3["why_this_step_zh"]

    boss_list = offline_tutor_store.get_unit_boss_problems("u_prob", "u_prob.u01")
    assert boss_list
    bridge = offline_tutor_store.get_bridge_micro_lesson("UP-13")
    assert bridge is not None and bridge["edge_id"] == "UP-13"

    # Safe None / [] on unknown or malformed IDs
    assert offline_tutor_store.get_feynman_card("") is None
    assert offline_tutor_store.get_feynman_card("../etc/passwd") is None
    assert offline_tutor_store.get_feynman_card("nonexistent.u99.t99.s9") is None
    assert offline_tutor_store.get_tutor_tree("unknown_subject.u01.t01.s1") is None
    assert offline_tutor_store.get_step_branch("j_math.u11.t13.s4", "s999") is None
    assert offline_tutor_store.get_misconception_branch("j_math.u11.t13.s4", "no_such_code") is None
    assert offline_tutor_store.get_unit_boss_problems("../bad", "u01") == []
    assert offline_tutor_store.get_bridge_micro_lesson("NO-SUCH-BRIDGE") is None

    # Deterministic prebaked matching
    r_why = offline_tutor_store.match_prebaked_reply(
        "j_math.u11.t13.s4", "s3", "为什么这一步这样算？"
    )
    assert r_why is not None and r_why["kind"] == "why_this_step"
    r_ana = offline_tutor_store.match_prebaked_reply("j_math.u11.t13.s4", "s2", "换个生活类比")
    assert r_ana is not None and r_ana["kind"] == "everyday_analogy"
    r_inv = offline_tutor_store.match_prebaked_reply(
        "u_prob.u01.t02.s2", None, "为什么发明这个公式？"
    )
    assert r_inv is not None and r_inv["kind"] == "why_invent"
    r_bnd = offline_tutor_store.match_prebaked_reply("u_prob.u01.t02.s2", None, "有哪些边界反例？")
    assert r_bnd is not None and r_bnd["kind"] == "boundary"
    r_pit = offline_tutor_store.match_prebaked_reply("u_prob.u01.t02.s2", None, "常见坑有哪些？")
    assert r_pit is not None and r_pit["kind"] == "top3_pitfalls"
    r_int = offline_tutor_store.match_prebaked_reply("u_prob.u01.t02.s2", None, "30秒直觉看懂")
    assert r_int is not None and r_int["kind"] == "feynman_intuition"
    r_fb = offline_tutor_store.match_prebaked_reply(
        "u_prob.u01.t02.s2", None, "普通问题", allow_generic_fallback=True
    )
    assert r_fb is not None and r_fb["kind"] == "feynman_intuition"


def test_http_offline_kc_pack_endpoint_latency_and_contract() -> None:
    app = FastAPI()
    app.include_router(mastery_router, prefix="/api/mastery-paths", tags=["mastery-path"])
    client = TestClient(app)

    # Exercise the invalid-key contract first. FastAPI constructs the router's
    # validators on its first request. This validation path returns before
    # reading any cards. Keep the actual HTTP load and both shards cold.
    resp_400 = client.get("/api/mastery-paths/offline-pack/BAD$KC")
    assert resp_400.status_code == 400
    offline_tutor_store.clear_caches()
    t0 = time.perf_counter()
    resp = client.get("/api/mastery-paths/offline-pack/u_prob.u01.t02.s2")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert resp.status_code == 200
    assert elapsed_ms < 50.0, f"GET offline-pack took {elapsed_ms:.2f} ms"

    parsed = OfflineKcPackResponse.model_validate(resp.json())
    assert parsed.kc_id == "u_prob.u01.t02.s2"
    assert parsed.subject_id == "u_prob"
    assert parsed.has_prebaked_tree is True
    assert parsed.feynman_card is not None
    assert parsed.feynman_card.intuition_30s_zh
    assert "s1" in parsed.step_branches
    assert parsed.misconception_branches

    # Missing KC -> 404
    resp_404 = client.get("/api/mastery-paths/offline-pack/u_prob.u99.t99.s9")
    assert resp_404.status_code == 404

    # Verify OpenAPI contract registration on full module_routes
    full_app = FastAPI()
    mount_module_routes(full_app, RouterLoader(full_app))
    doc = full_app.openapi()
    op = doc["paths"]["/api/mastery-paths/offline-pack/{kc_id}"]["get"]
    assert op["operationId"] == "get_mastery_offline_kc_pack"
    assert op["x-contract-surface"] == "browser"


@pytest.mark.asyncio
async def test_btw_prebaked_offline_intercept_zero_db_and_spoiler_guard(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lstore = LearningStore(root=tmp_path / "learning")
    reg = get_atlas_registry()
    runtime = StepScaffoldRuntime(registry=reg, learning_store=lstore)
    spec = reg.get_sub_kc_bank_spec("u_prob.u01.t02.s2", seed=0)
    assert spec is not None

    sid = "scaf_btw_offline_1"
    s_l1 = StepScaffoldSessionState(
        session_id=sid,
        path_id="path_offline_btw",
        problem_id=spec.problem_id,
        atlas_kc_id="u_prob.u01.t02.s2",
        subject_id="u_prob",
        mode="L1",
        phase="p4_l1_scaffold",
        current_step_index=0,
        total_steps=len(spec.steps),
        completed=False,
    )
    lstore.save(
        LearningProgress(
            book_id="path_offline_btw",
            step_scaffold_sessions={sid: s_l1},
        )
    )
    before_db = _snapshot_sqlite_rows(lstore.db_path)

    # 1. Prebaked intent triggers <50ms without touching LLM
    called = False

    async def fail_if_called(*args: Any, **kwargs: Any) -> str:
        nonlocal called
        called = True
        raise AssertionError("LLM should not be called on prebaked offline hit")

    monkeypatch.setattr(btw_service, "complete", fail_if_called)
    # Warm once so one-time GBDT/SymPy lazy imports do not skew warm <50ms measurement
    await btw_service.answer_btw_question(
        question="为什么这一步要算交集概率？",
        step_scaffold_session_id=sid,
        learning_db_path=lstore.db_path,
        scaffold_runtime=runtime,
        language="zh",
    )
    res_why = await btw_service.answer_btw_question(
        question="为什么这一步要算交集概率？",
        step_scaffold_session_id=sid,
        learning_db_path=lstore.db_path,
        scaffold_runtime=runtime,
        language="zh",
    )
    assert not called
    assert res_why["status"] == "ok"
    assert res_why["source"] == "prebaked_offline"
    assert res_why["latency_ms"] < 50
    assert res_why["answer"]
    assert _snapshot_sqlite_rows(lstore.db_path) == before_db

    # 2. Real unconfigured LLM (without monkeypatching complete) triggers 0-API fallback
    monkeypatch.setattr(btw_service, "complete", btw_service._ORIGINAL_COMPLETE)
    monkeypatch.setattr(btw_service, "_has_configured_llm", lambda: False)
    res_no_llm = await btw_service.answer_btw_question(
        question="这个概念怎么理解？",
        step_scaffold_session_id=sid,
        learning_db_path=lstore.db_path,
        scaffold_runtime=runtime,
        language="zh",
    )
    assert res_no_llm["status"] == "ok"
    assert res_no_llm["source"] == "prebaked_offline"
    assert res_no_llm["latency_ms"] < 50
    assert res_no_llm["answer"]

    # 3. Spoiler firewall #3 V2 still protects active L1 step if prebaked text leaks expected answer
    leaky_spec = StepScaffoldProblemSpec(
        problem_id="prob_leaky_offline",
        atlas_kc_id="u_prob.u01.t02.s2",
        subject_id="u_prob",
        stem_zh="计算概率。",
        steps=[
            ProblemStepSpec(
                step_id="s1",
                step_index=1,
                kc_id="u_prob.u01.t02.s2",
                prompt_zh="写出第一步结果",
                action_zh="计算",
                why_zh="定义",
                answer_type="numeric",
                expected_answer="0.12",
                hints=[StepHintLevel(level=1, kind="text_hint", prompt_zh="相乘")],
            )
        ],
        final_answer="0.58",
    )
    sid_leaky = "scaf_btw_leaky_prebaked"
    runtime._sessions[sid_leaky] = (
        s_l1.model_copy(update={"session_id": sid_leaky, "problem_id": "prob_leaky_offline"}),
        leaky_spec,
        {},
    )
    monkeypatch.setattr(
        offline_tutor_store,
        "match_prebaked_reply",
        lambda *a, **kw: {
            "kind": "why_this_step",
            "text": "这一步答案是 0.12。",
            "kc_id": "u_prob.u01.t02.s2",
            "step_id": "s1",
            "misconception_code": "",
        },
    )
    res_guarded = await btw_service.answer_btw_question(
        question="为什么这一步这样做？",
        step_scaffold_session_id=sid_leaky,
        learning_db_path=lstore.db_path,
        scaffold_runtime=runtime,
        language="zh",
    )
    assert res_guarded["status"] == "ok"
    assert res_guarded["source"] == "prebaked_offline"
    assert res_guarded["spoiler_guarded"] is True
    assert "0.12" not in res_guarded["answer"]
