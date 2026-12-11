from __future__ import annotations

import ast
import inspect
from pathlib import Path
import re
import tomllib

DT_SRC = Path(__file__).resolve().parents[3]


DEEPTUTOR_ROOT = DT_SRC / "deeptutor"


ROUTERS_ROOT = DEEPTUTOR_ROOT / "api" / "routers"


def test_no_global_sys_stdout_hijack_in_routers() -> None:
    """SEC-H3 class invariant: async API/WS routers must never reassign process-wide sys.stdout."""
    offenders: list[str] = []
    for py_file in sorted(ROUTERS_ROOT.rglob("*.py")):
        source = py_file.read_text(encoding="utf-8", errors="ignore")
        for idx, line in enumerate(source.splitlines(), 1):
            if re.search(r"\bsys\.stdout\s*=", line):
                offenders.append(f"{py_file.relative_to(DT_SRC)}:{idx}: {line.strip()}")
    assert not offenders, f"SEC-H3 regression: global sys.stdout mutation in routers: {offenders}"


def test_no_unsafe_archive_extraction_or_commonprefix() -> None:
    """SEC-H6 class invariant: ban raw extractall() without safe filter and os.path.commonprefix()."""
    offenders: list[str] = []
    for py_file in sorted(DEEPTUTOR_ROOT.rglob("*.py")):
        source = py_file.read_text(encoding="utf-8", errors="ignore")
        for idx, line in enumerate(source.splitlines(), 1):
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            if "os.path.commonprefix(" in line:
                offenders.append(f"{py_file.relative_to(DT_SRC)}:{idx}: commonprefix -> {stripped}")
            if re.search(r"\.extractall\(", line) and "filter=" not in line:
                offenders.append(
                    f"{py_file.relative_to(DT_SRC)}:{idx}: unsafe extractall -> {stripped}"
                )
    assert not offenders, f"SEC-H6 archive safety violations: {offenders}"


def test_obsidian_request_model_and_auth_compat_signatures() -> None:
    """PLAT-H1 & SEC-M1 invariants: Pydantic payload attributes & compat handler params must exist."""
    from deeptutor.api.routers.auth import change_password, change_password_compat
    from deeptutor.api.routers.practice.ecosystem_routes import ObsidianSyncRequest

    assert "limit" in ObsidianSyncRequest.model_fields, (
        "PLAT-H1 regression: ObsidianSyncRequest missing 'limit' field used by sync_to_obsidian_vault_endpoint"
    )
    compat_params = set(inspect.signature(change_password_compat).parameters.keys())
    target_params = set(inspect.signature(change_password).parameters.keys())
    assert "response" in compat_params and target_params.issubset(compat_params | {"request"}), (
        f"SEC-M1 regression: change_password_compat params {compat_params} missing required params from {target_params}"
    )


def test_pyproject_integrity_and_bandit_security_rules() -> None:
    """DEBT/PLAT-M2 invariant: pyproject.toml must not reference deleted wheels or skip critical Bandit rules."""
    data = tomllib.loads((DT_SRC / "pyproject.toml").read_text(encoding="utf-8"))
    opt_deps = data.get("tool", {}).get("deeptutor", {}).get("optional-dependencies", {})
    full_deps = opt_deps.get("full", [])
    assert not any("deeptutor-books" in d for d in full_deps), (
        "PLAT-M2 regression: pyproject.toml [full] still references deleted deeptutor-books package"
    )

    core_deps = "\n".join(data.get("project", {}).get("dependencies", []))
    for required_pkg in ("lxml", "sympy", "zstandard", "qrcode"):
        assert required_pkg in core_deps.lower(), (
            f"PLAT-M2 regression: runtime dependency '{required_pkg}' missing from pyproject.toml dependencies"
        )

    bandit_skips = set(data.get("tool", {}).get("bandit", {}).get("skips", []))
    for forbidden_skip in ("B202", "B301", "B501"):
        assert forbidden_skip not in bandit_skips, (
            f"DEBT-M2 regression: Bandit must not skip high-risk rule {forbidden_skip}"
        )


def test_zero_broken_internal_imports_in_production() -> None:
    """Class invariant: every `deeptutor.*` import in production code must resolve to an existing module."""
    broken: list[str] = []
    for py_file in sorted(DEEPTUTOR_ROOT.rglob("*.py")):
        if "__pycache__" in py_file.parts or "tests" in py_file.parts:
            continue
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            mods: list[str] = []
            if isinstance(node, ast.Import):
                mods = [a.name for a in node.names if a.name.startswith("deeptutor.")]
            elif (
                isinstance(node, ast.ImportFrom)
                and node.level == 0
                and node.module
                and node.module.startswith("deeptutor.")
            ):
                mods = [node.module]
            for mod in mods:
                parts = mod.split(".")
                base = DT_SRC.joinpath(*parts)
                if not base.with_suffix(".py").exists() and not (base / "__init__.py").exists():
                    parent = DT_SRC.joinpath(*parts[:-1])
                    if isinstance(node, ast.ImportFrom) or (
                        not parent.with_suffix(".py").exists()
                        and not (parent / "__init__.py").exists()
                    ):
                        broken.append(f"{py_file.relative_to(DT_SRC)}:{node.lineno} -> {mod}")
    assert not broken, (
        f"Broken internal production imports found (ModuleNotFoundError timebombs): {broken}"
    )


APPS_ROOT = DT_SRC / "apps"


def test_cognition_projects_scoped_ledger_and_reaches_deep_solve(tmp_path, monkeypatch):
    import asyncio
    import time
    from unittest.mock import AsyncMock

    from deeptutor.core.stream import StreamEvent, StreamEventType
    from deeptutor.services.cognition.memory_claims import MemoryScope
    from deeptutor.services.cognition.store import append_cognitive_evidence, resolve_or_mint_kc
    from deeptutor.services.learning_journal.store import LearningJournalStore
    from deeptutor.services.memory.store import MemoryStore
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore
    from deeptutor.services.session.turn_runtime import TurnRuntimeManager
    from deeptutor.tarn_core.cognition import _collect_bkt_weak_kps
    from tests.services.session.test_capability_routing import _configure_runtime

    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setenv("DEEPTUTOR_WORKSPACE_ROOT", str(tmp_path))
    _configure_runtime(monkeypatch, {"global_enabled": False}, tmp_path)
    monkeypatch.setattr("deeptutor.services.memory.get_memory_store", MemoryStore)
    monkeypatch.setattr(
        "deeptutor.services.learning_journal.get_learning_journal_store", LearningJournalStore
    )
    scope = MemoryScope("student", "math", tmp_path / "cognition.db", frozenset({"authorized"}))
    monkeypatch.setattr(MemoryScope, "current", classmethod(lambda cls: scope))
    with scope.connect() as conn:
        for name, material in (("Factoring", "authorized"), ("Redacted theorem", "private")):
            kc = resolve_or_mint_kc(
                conn, user_id=scope.user, workspace_id=scope.workspace, label=name
            )
            append_cognitive_evidence(
                conn,
                user_id=scope.user,
                workspace_id=scope.workspace,
                event={
                    "event_id": "attempt-" + material,
                    "source_brain": "practice",
                    "event_kind": "quiz_attempt",
                    "kc_id": kc,
                    "is_correct": 0,
                    "material_id": material,
                    "observed_at": time.time(),
                },
            )
    weak = _collect_bkt_weak_kps()
    assert [row["name"] for row in weak] == ["Factoring"]
    assert 0 <= weak[0]["mastery"] < 0.65
    contexts = []

    class Capture:
        def __init__(self, **kwargs):
            pass

        async def handle(self, context):
            contexts.append(context)
            yield StreamEvent(
                type=StreamEventType.DONE, source=context.active_capability, metadata={}
            )

    monkeypatch.setattr("deeptutor.runtime.orchestrator.ChatOrchestrator", Capture)

    async def run():
        runtime = TurnRuntimeManager(SQLiteSessionStore(tmp_path / "session.db"))
        monkeypatch.setattr(runtime, "_maybe_generate_session_title", AsyncMock())
        _, turn = await runtime.start_turn(
            {
                "type": "start_turn",
                "content": "Explain this algebraic step.",
                "capability": "deep_solve",
                "language": "en",
                "config": {"auto_route": False},
            }
        )
        events = [event async for event in runtime.subscribe_turn(turn["id"], after_seq=0)]
        assert not [event for event in events if event["type"] == "error"]
        assert (await runtime.store.get_turn(turn["id"]))["status"] == "completed"

    asyncio.run(run())
    assert len(contexts) == 1 and contexts[0].active_capability == "deep_solve"
    tail = contexts[0].metadata["turn_pedagogy_snapshot"]
    assert "Factoring" in tail and "R=" in tail and "Redacted theorem" not in tail


def test_telemetry_reads_real_usage_summary_keys_and_emits_material_import() -> None:
    """RL-5 Telemetry invariant: executor must read real summarize_calls() keys; material import must emit event."""
    exec_text = (DEEPTUTOR_ROOT / "services" / "session" / "turns" / "executor.py").read_text(
        encoding="utf-8"
    )
    assert '"total_calls"' in exec_text, (
        "executor.py beta telemetry fails to read real summarize_calls()['total_calls'] key!"
    )

    # first_material_imported must be emitted by at least one production (non-test, non-schema) backend module
    emitters: list[str] = []
    for py_file in DEEPTUTOR_ROOT.rglob("*.py"):
        if py_file.name == "beta_telemetry.py" or "tests" in py_file.parts:
            continue
        txt = py_file.read_text(encoding="utf-8", errors="ignore")
        if "first_material_imported" in txt:
            emitters.append(str(py_file.relative_to(DT_SRC)))
    assert emitters, (
        "Telemetry regression: 'first_material_imported' has ZERO production emitters (breaks d0_activated)!"
    )


def test_pyodide_code_grading_is_wired_in_production() -> None:
    """Zero-Orphan-Wire invariant: Pyodide grading parser must be called by a production router/service."""
    prod_callers: list[str] = []
    for py_file in DEEPTUTOR_ROOT.rglob("*.py"):
        if py_file.name == "code_sandbox.py" or "tests" in py_file.parts:
            continue
        txt = py_file.read_text(encoding="utf-8", errors="ignore")
        if "parse_pyodide_grading_output" in txt:
            prod_callers.append(str(py_file.relative_to(DT_SRC)))
    assert prod_callers, (
        "Zero-Orphan-Wire violation: parse_pyodide_grading_output has ZERO production callers!"
    )


def test_browser_clipper_probes_real_fastapi_health_endpoint() -> None:
    """PLAT-H2 invariant: Browser Clipper must probe a real mounted FastAPI health route."""
    from deeptutor.api.main import app

    mounted = {getattr(r, "path", "") for r in app.routes}
    bg_js = (APPS_ROOT / "browser-clipper" / "background.js").read_text(encoding="utf-8")
    probed = re.findall(r'fetchImpl\(`\$\{origin\.replace\([^)]+\)\}(/[^`"]+)`', bg_js)
    assert probed, "Could not locate health probe URL in browser-clipper/background.js"
    for endpoint in probed:
        assert endpoint in mounted, (
            f"PLAT-H2 regression: Browser Clipper probes '{endpoint}', which does NOT exist in FastAPI routes!"
        )
