"""Benchmark cold-start latency, jsonschema lazy-loading, prompt budgets, SQLite pool, and EQP.

Spawns clean isolated subprocesses with fresh temporary DEEPTUTOR_HOME and
DEEPTUTOR_DATA_DIR directories and reports:
1) Eager cold start (DEEPTUTOR_DESKTOP_LAZY_ROUTERS=0)
2) Desktop lazy cold start (DEEPTUTOR_DESKTOP_LAZY_ROUTERS=1, WARM_AFTER_HOME=1)
3) zh/en agentic_chat.yaml byte sizes and single-turn messages[0] token counts
4) Optional --sqlite-pool-bench (100x read-only pooled vs unpooled comparison)
5) Optional --slow-eqp-check (EXPLAIN QUERY PLAN across all 17 composite indexes)
6) router_index_fresh via validate_router_index
"""

from __future__ import annotations

import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

DT_SRC = Path(__file__).resolve().parents[1]

_PROBE_SCRIPT = r"""
import asyncio
import json
import os
import sys
import time

sys.path.insert(0, os.environ["BENCH_DT_SRC"])
t0 = time.perf_counter()
import deeptutor.api.main as main_mod
t1 = time.perf_counter()

async def _run_lifespan():
    cm = main_mod.lifespan(main_mod.app)
    s0 = time.perf_counter()
    await cm.__aenter__()
    s1 = time.perf_counter()
    ready = bool(getattr(main_mod.app.state, "ready", False))
    await cm.__aexit__(None, None, None)
    return s1 - s0, ready

lifespan_s, ready = asyncio.run(_run_lifespan())
result = {
    "import_ms": round((t1 - t0) * 1000.0, 2),
    "lifespan_ms": round(lifespan_s * 1000.0, 2),
    "total_ms": round(((t1 - t0) + lifespan_s) * 1000.0, 2),
    "ready": ready,
    "jsonschema_loaded": "jsonschema" in sys.modules,
}
print("__BENCH_RESULT__" + json.dumps(result))
"""


def _run_cold_start_probe(*, lazy_routers: bool, warm_after_home: bool) -> dict[str, object]:
    tmp_home = Path(tempfile.mkdtemp(prefix="lucern_bench_"))
    try:
        data_dir = tmp_home / "data"
        env = dict(os.environ)
        env["DEEPTUTOR_HOME"] = str(tmp_home)
        env["DEEPTUTOR_DATA_DIR"] = str(data_dir)
        env["DEEPTUTOR_DESKTOP_LAZY_ROUTERS"] = "1" if lazy_routers else "0"
        env["DEEPTUTOR_DESKTOP_WARM_AFTER_HOME"] = "1" if warm_after_home else "0"
        if warm_after_home:
            env["DEEPTUTOR_DESKTOP_INSTANCE"] = "bench"
        else:
            env.pop("DEEPTUTOR_DESKTOP_INSTANCE", None)
        env["BENCH_DT_SRC"] = str(DT_SRC)
        env["PYTHONIOENCODING"] = "utf-8"

        proc = subprocess.run(
            [sys.executable, "-c", _PROBE_SCRIPT],
            cwd=str(DT_SRC),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
        for line in proc.stdout.splitlines():
            if line.startswith("__BENCH_RESULT__"):
                return json.loads(line.removeprefix("__BENCH_RESULT__"))
        raise RuntimeError(
            f"Cold-start probe failed (rc={proc.returncode}):\n{proc.stdout}\n{proc.stderr}"
        )
    finally:
        shutil.rmtree(tmp_home, ignore_errors=True)


def _measure_prompt_budgets() -> dict[str, object]:
    if str(DT_SRC) not in sys.path:
        sys.path.insert(0, str(DT_SRC))
    import yaml

    from deeptutor.agents.loop.prompt_blocks import ChatPromptAssembler
    from deeptutor.core.context import UnifiedContext

    try:
        import tiktoken

        enc = tiktoken.get_encoding("cl100k_base")
        count_tokens = lambda s: len(enc.encode(s))
        tokenizer = "cl100k_base"
    except Exception:
        count_tokens = lambda s: max(1, (len(s) + 1) // 2)
        tokenizer = "char_fallback"

    out: dict[str, object] = {"tokenizer": tokenizer}
    for lang in ("zh", "en"):
        yaml_path = DT_SRC / "deeptutor" / "agents" / "chat" / "prompts" / lang / "agentic_chat.yaml"
        data = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
        asm = ChatPromptAssembler(prompts=data, language=lang)
        blocks = asm.blocks(context=UnifiedContext(user_message="hi"), tool_manifest="")
        stable, _ = asm.split_for_replay(blocks)
        rendered = asm.render(stable)
        out[lang] = {
            "yaml_bytes": yaml_path.stat().st_size,
            "messages_0_chars": len(rendered),
            "messages_0_tokens": count_tokens(rendered),
        }
    return out


def _ensure_dt_src_on_path() -> None:
    if str(DT_SRC) not in sys.path:
        sys.path.insert(0, str(DT_SRC))


def _drain_sqlite_pool() -> None:
    _ensure_dt_src_on_path()
    from deeptutor.services.storage import sqlite_conn

    for fn_name in ("checkpoint_and_close_sqlite_pool", "close_thread_local_connections"):
        fn = getattr(sqlite_conn, fn_name, None)
        if callable(fn):
            fn()
            return


def _check_router_index_fresh() -> dict[str, object]:
    _ensure_dt_src_on_path()
    from deeptutor.api.router_index_fingerprint import validate_router_index

    try:
        validate_router_index(DT_SRC / "deeptutor" / "api")
        return {"fresh": True, "error": None}
    except Exception as exc:
        return {"fresh": False, "error": str(exc)}


def _run_sqlite_pool_bench(*, iterations: int = 100, budget_ms: float = 10.0) -> dict[str, object]:
    _ensure_dt_src_on_path()
    from deeptutor.services.storage.sqlite_conn import open_sqlite
    from deeptutor.services.storage.store_registry import read_database

    prev_pool_env = os.environ.get("LUCERN_SQLITE_POOL")
    try:
        with tempfile.TemporaryDirectory(prefix="lucern_pool_bench_") as tmp_dir:
            db_path = Path(tmp_dir) / "pool_bench.sqlite3"
            with open_sqlite(db_path) as conn:
                conn.execute(
                    "CREATE TABLE IF NOT EXISTS bench_items (id INTEGER PRIMARY KEY, val TEXT NOT NULL)"
                )
                conn.executemany(
                    "INSERT INTO bench_items (id, val) VALUES (?, ?)",
                    [(i, f"item-{i}") for i in range(1, 11)],
                )
            _drain_sqlite_pool()

            def _measure(pool_flag: str) -> float:
                os.environ["LUCERN_SQLITE_POOL"] = pool_flag
                _drain_sqlite_pool()
                with read_database(db_path) as conn:
                    conn.execute("SELECT val FROM bench_items WHERE id = ?", (1,)).fetchone()
                t0 = time.perf_counter()
                for idx in range(iterations):
                    target_id = (idx % 10) + 1
                    with read_database(db_path) as conn:
                        row = conn.execute(
                            "SELECT val FROM bench_items WHERE id = ?", (target_id,)
                        ).fetchone()
                        if row is None:
                            raise RuntimeError("Unexpected missing row in pool benchmark")
                t1 = time.perf_counter()
                _drain_sqlite_pool()
                return (t1 - t0) * 1000.0

            pooled_ms = _measure("1")
            unpooled_ms = _measure("0")
            return {
                "iterations": iterations,
                "pooled_total_ms": round(pooled_ms, 3),
                "pooled_per_op_ms": round(pooled_ms / float(iterations), 4),
                "unpooled_total_ms": round(unpooled_ms, 3),
                "unpooled_per_op_ms": round(unpooled_ms / float(iterations), 4),
                "speedup_x": round(unpooled_ms / max(pooled_ms, 0.001), 1),
                "budget_ms": budget_ms,
                "within_budget": pooled_ms < budget_ms,
            }
    finally:
        _drain_sqlite_pool()
        if prev_pool_env is None:
            os.environ.pop("LUCERN_SQLITE_POOL", None)
        else:
            os.environ["LUCERN_SQLITE_POOL"] = prev_pool_env


_EQP_QUERIES: tuple[tuple[str, str, str, tuple[object, ...]], ...] = (
    (
        "01_nb_mistakes_active",
        "idx_nb_mistakes_active",
        "SELECT id FROM notebook_entries WHERE is_correct = 0 AND suppress_fsrs = 0 ORDER BY updated_at DESC LIMIT 20",
        (),
    ),
    (
        "02_nb_subject_created",
        "idx_nb_subject_created",
        "SELECT id FROM notebook_entries WHERE subject_id = ? ORDER BY created_at DESC LIMIT 20",
        ("h_math",),
    ),
    (
        "03_nb_kp_id",
        "idx_nb_kp_id",
        "SELECT COUNT(*) FROM notebook_entries WHERE knowledge_point_id = ?",
        ("kc_1",),
    ),
    (
        "04_messages_session_id",
        "idx_messages_session_id",
        "SELECT id, content FROM messages WHERE session_id = ? ORDER BY id ASC LIMIT 50",
        ("s1",),
    ),
    (
        "05_nb_entry_cat_category",
        "idx_nb_entry_cat_category",
        "SELECT entry_id FROM notebook_entry_categories WHERE category_id = ?",
        (1,),
    ),
    (
        "06_cognitive_kcs_domain",
        "idx_cognitive_kcs_domain",
        "SELECT kc_id FROM cognitive_kcs WHERE user_id = ? AND workspace_id = ? AND domain_tag = ? AND status = ?",
        ("local", "default", "stem_atlas:h_math", "active"),
    ),
    (
        "07_cognitive_kcs_origin",
        "idx_cognitive_kcs_origin",
        "SELECT kc_id FROM cognitive_kcs WHERE origin_kind = ? AND workspace_id = ?",
        ("bootstrap", "default"),
    ),
    (
        "08_kc_edges_src",
        "idx_kc_edges_src",
        "SELECT dst_kc_id FROM kc_graph_edges WHERE src_kc_id = ? AND edge_type = ?",
        ("kc_a", "prerequisite_of"),
    ),
    (
        "09_kc_edges_dst",
        "idx_kc_edges_dst",
        "SELECT src_kc_id FROM kc_graph_edges WHERE dst_kc_id = ? AND edge_type = ?",
        ("kc_b", "prerequisite_of"),
    ),
    (
        "10_kc_aliases_kc",
        "idx_kc_aliases_kc",
        "SELECT alias_norm FROM kc_aliases WHERE kc_id = ?",
        ("kc_a",),
    ),
    (
        "11_kc_obj_path",
        "idx_kc_obj_path",
        "SELECT kc_id FROM kc_objective_links WHERE path_id = ? AND objective_id = ?",
        ("p1", "o1"),
    ),
    (
        "12_kc_obj_kc",
        "idx_kc_obj_kc",
        "SELECT path_id, objective_id FROM kc_objective_links WHERE kc_id = ?",
        ("kc_a",),
    ),
    (
        "13_cbt_scope_kc",
        "idx_cbt_scope_kc",
        "SELECT edge_id FROM cognitive_bitemporal_edges WHERE user_id = ? AND workspace_id = ? AND kc_id = ?",
        ("local", "default", "kc_a"),
    ),
    (
        "14_cbt_source_event",
        "idx_cbt_source_event",
        "SELECT edge_id FROM cognitive_bitemporal_edges WHERE user_id = ? AND workspace_id = ? AND source_event_id = ?",
        ("local", "default", "ev_1"),
    ),
    (
        "15_feedback_entry",
        "idx_feedback_entry",
        "SELECT id FROM practice_feedback_events WHERE entry_id = ?",
        (1,),
    ),
    (
        "16_wiki_pages_subject",
        "idx_wiki_pages_subject",
        "SELECT page_key FROM wiki_pages WHERE user_id = ? AND workspace_id = ? AND subject_id = ? ORDER BY updated_at DESC",
        ("local", "default", "h_math"),
    ),
    (
        "17_sessions_subject_updated",
        "idx_sessions_subject_updated",
        "SELECT id FROM sessions WHERE subject_id = ? AND deleted_at IS NULL ORDER BY updated_at DESC LIMIT 20",
        ("h_math",),
    ),
)


def _run_slow_eqp_check() -> dict[str, object]:
    _ensure_dt_src_on_path()
    from deeptutor.services.cognition.schema import ensure_cognition_schema
    from deeptutor.services.practice.feedback_engine import initialize_feedback_tables
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore
    from deeptutor.services.storage.sqlite_conn import connect_sqlite
    from deeptutor.services.storage.store_registry import SQLiteStoreRegistry
    from deeptutor.services.wiki.schema import ensure_wiki_schema

    prev_home = os.environ.get("DEEPTUTOR_HOME")
    prev_data = os.environ.get("DEEPTUTOR_DATA_DIR")
    try:
        with tempfile.TemporaryDirectory(prefix="lucern_eqp_check_") as tmp_dir:
            tmp_root = Path(tmp_dir)
            os.environ["DEEPTUTOR_HOME"] = str(tmp_root)
            os.environ["DEEPTUTOR_DATA_DIR"] = str(tmp_root / "data")
            SQLiteStoreRegistry.reset_all()

            db_path = tmp_root / "data" / "user" / "chat_history.db"
            SQLiteSessionStore(db_path=db_path)
            with closing(connect_sqlite(db_path, pooled=False)) as conn:
                ensure_cognition_schema(conn)
                initialize_feedback_tables(conn)
                ensure_wiki_schema(conn)
                conn.commit()

                existing_indexes = {
                    row[0]
                    for row in conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='index'"
                    ).fetchall()
                }
                plans: list[dict[str, object]] = []
                scan_failures: list[str] = []
                for name, expected_idx, sql, params in _EQP_QUERIES:
                    rows = conn.execute(f"EXPLAIN QUERY PLAN {sql}", params).fetchall()
                    details = [str(row[-1]) for row in rows]
                    joined = " | ".join(details)
                    upper = joined.upper()
                    has_scan = any(
                        (
                            ("SCAN " in d.upper() or d.upper().startswith("SCAN"))
                            and "USING INDEX" not in d.upper()
                            and "USING COVERING INDEX" not in d.upper()
                        )
                        for d in details
                    )
                    has_temp_sort = "USE TEMP B-TREE FOR ORDER BY" in upper
                    index_present = expected_idx in existing_indexes
                    index_used = expected_idx in joined
                    ok = (not has_scan) and (not has_temp_sort) and index_present and index_used
                    if not ok:
                        scan_failures.append(name)
                    plans.append(
                        {
                            "query": name,
                            "expected_index": expected_idx,
                            "index_present": index_present,
                            "index_used": index_used,
                            "has_scan": has_scan,
                            "has_temp_sort": has_temp_sort,
                            "plan": details,
                            "passed": ok,
                        }
                    )
            SQLiteStoreRegistry.reset_all()
            _drain_sqlite_pool()
            return {
                "total_queries": len(_EQP_QUERIES),
                "unintended_scans": len(scan_failures),
                "failed_queries": scan_failures,
                "all_passed": len(scan_failures) == 0,
                "plans": plans,
            }
    finally:
        SQLiteStoreRegistry.reset_all()
        _drain_sqlite_pool()
        if prev_home is None:
            os.environ.pop("DEEPTUTOR_HOME", None)
        else:
            os.environ["DEEPTUTOR_HOME"] = prev_home
        if prev_data is None:
            os.environ.pop("DEEPTUTOR_DATA_DIR", None)
        else:
            os.environ["DEEPTUTOR_DATA_DIR"] = prev_data


def main() -> int:
    parser = argparse.ArgumentParser(description="Benchmark Lucern cold-start and prompt budgets.")
    parser.add_argument("--eager-budget-ms", type=float, default=1450.0)
    parser.add_argument("--desktop-budget-ms", type=float, default=1150.0)
    parser.add_argument("--zh-yaml-max-bytes", type=int, default=14000)
    parser.add_argument("--en-yaml-max-bytes", type=int, default=16000)
    parser.add_argument("--max-system-tokens", type=int, default=1500)
    parser.add_argument("--pool-budget-ms", type=float, default=10.0)
    parser.add_argument("--sqlite-pool-bench", action="store_true")
    parser.add_argument("--slow-eqp-check", action="store_true")
    parser.add_argument("--desktop-no-jsonschema", action="store_true")
    parser.add_argument("--report-only", action="store_true")
    args = parser.parse_args()

    run_cold_start = args.report_only or args.desktop_no_jsonschema or (
        not args.sqlite_pool_bench and not args.slow_eqp_check
    )

    checks: dict[str, bool] = {}
    report: dict[str, object] = {}

    if run_cold_start:
        eager = _run_cold_start_probe(lazy_routers=False, warm_after_home=False)
        desktop = _run_cold_start_probe(lazy_routers=True, warm_after_home=True)
        prompts = _measure_prompt_budgets()
        report["eager"] = eager
        report["desktop_lazy"] = desktop
        report["prompts"] = prompts
        checks.update(
            {
                "eager_no_jsonschema": eager["jsonschema_loaded"] is False,
                "desktop_no_jsonschema": desktop["jsonschema_loaded"] is False,
                "eager_within_budget": float(eager["total_ms"]) <= args.eager_budget_ms,
                "desktop_within_budget": float(desktop["total_ms"]) <= args.desktop_budget_ms,
                "zh_yaml_within_budget": prompts["zh"]["yaml_bytes"] <= args.zh_yaml_max_bytes,
                "en_yaml_within_budget": prompts["en"]["yaml_bytes"] <= args.en_yaml_max_bytes,
                "zh_system_tokens_within_budget": prompts["zh"]["messages_0_tokens"] <= args.max_system_tokens,
                "en_system_tokens_within_budget": prompts["en"]["messages_0_tokens"] <= args.max_system_tokens,
            }
        )

    if args.sqlite_pool_bench:
        pool_bench = _run_sqlite_pool_bench(budget_ms=args.pool_budget_ms)
        report["sqlite_pool_bench"] = pool_bench
        checks["sqlite_pool_within_budget"] = bool(pool_bench["within_budget"])

    if args.slow_eqp_check:
        eqp_check = _run_slow_eqp_check()
        report["slow_eqp_check"] = eqp_check
        checks["slow_eqp_zero_scans"] = bool(eqp_check["all_passed"])

    router_index = _check_router_index_fresh()
    report["router_index"] = router_index
    checks["router_index_fresh"] = bool(router_index["fresh"])

    report["checks"] = checks
    report["all_passed"] = all(checks.values())

    print(json.dumps(report, indent=2, ensure_ascii=False))
    if args.report_only:
        return 0
    return 0 if report["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
