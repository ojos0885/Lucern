"""Hierarchical Review Workbench: Subject Overview, Diagnosis, Prereq Detour & Attempt Archive (M8-Review §3–§4).

Implements:
- `get_subjects_overview` / `get_subjects_overview_multi` (3 batch SQLs, <15ms)
- `get_subject_diagnosis` (5 batch SQLs + Patch #21 misconception dedup, <25ms)
- `launch_prereq_detour` (Patch #23 all-5-boundary handling on `push_detour_frame`)
- `list_attempt_history` / `list_attempt_history_multi` (3-table dedup + keyset cursor pagination)
- `get_question_attempt_archive` (per-question lifecycle archive with step verdicts & scratchpad URLs)
"""

from __future__ import annotations

import asyncio
import base64
from collections import OrderedDict
from copy import deepcopy
from datetime import datetime, timedelta
from datetime import time as dt_time
import json
import logging
import os
from pathlib import Path
import sqlite3
import threading
import time
from typing import Any
from weakref import WeakKeyDictionary
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from deeptutor.services.storage.sqlite_conn import open_sqlite

from .learner_model import (
    _compute_kc_confidence_safe,
    _is_kp_folded_safe,
    exclude_paper_fsrs_entry_sql,
)
from .scheduler import compute_card_retrievability
from .storage import _DUE_AT_SQL, _IS_UNSEEN_BANK_SQL, initialize_practice
from .taxonomy import (
    STEM_SUBJECT_GRADE_BAND,
    STEM_SUBJECT_IDS,
    PracticeScopeFilter,
    _db_file_signature,
    backfill_review_taxonomy_batch,
    build_taxonomy_scope_sql,
    mark_taxonomy_backfill_checked,
    schedule_background_taxonomy_backfill,
    should_schedule_taxonomy_backfill,
)

logger = logging.getLogger(__name__)

_MULTI_READ_CACHE_TTL_S = 60.0
_MULTI_READ_CACHE_MAX_ENTRIES = 128
_MULTI_READ_CACHE_LOCK = threading.Lock()
_MULTI_READ_CACHE: OrderedDict[
    tuple[Any, ...], tuple[float, tuple[Any, ...], dict[str, Any]]
] = OrderedDict()


def _multi_read_cache_get(
    cache_key: tuple[Any, ...],
    current_sigs: tuple[Any, ...],
    now_mono: float,
) -> dict[str, Any] | None:
    snapshot: dict[str, Any] | None = None
    with _MULTI_READ_CACHE_LOCK:
        cached = _MULTI_READ_CACHE.get(cache_key)
        if cached is not None:
            if now_mono <= cached[0] and cached[1] == current_sigs:
                _MULTI_READ_CACHE.move_to_end(cache_key)
                snapshot = cached[2]
            else:
                _MULTI_READ_CACHE.pop(cache_key, None)
    if snapshot is None:
        return None
    return deepcopy(snapshot)


def _multi_read_cache_set(
    cache_key: tuple[Any, ...],
    post_sigs: tuple[Any, ...],
    value: dict[str, Any],
) -> None:
    snapshot = deepcopy(value)
    now_mono = time.monotonic()
    with _MULTI_READ_CACHE_LOCK:
        expired = [k for k, (exp, _, _) in _MULTI_READ_CACHE.items() if now_mono > exp]
        for k in expired:
            _MULTI_READ_CACHE.pop(k, None)
        _MULTI_READ_CACHE[cache_key] = (
            now_mono + _MULTI_READ_CACHE_TTL_S,
            post_sigs,
            snapshot,
        )
        _MULTI_READ_CACHE.move_to_end(cache_key)
        while len(_MULTI_READ_CACHE) > _MULTI_READ_CACHE_MAX_ENTRIES:
            _MULTI_READ_CACHE.popitem(last=False)
_WS_PATHS_CACHE: dict[tuple[Any, ...], tuple[tuple[str, Path, Path], ...]] = {}
_WS_LAYOUTS_CACHE: dict[tuple[Any, ...], tuple[tuple[str, str, Any, Path, Path, Path], ...]] = {}
_PRACTICE_INIT_LOCK = threading.Lock()
_PRACTICE_INIT_CACHE: dict[str, tuple[int, int, int]] = {}
_LEARNING_DIR_HAS_JSON_CACHE: dict[str, tuple[int, bool]] = {}
_SINGLEFLIGHT_LOOP_LOCKS: WeakKeyDictionary[
    asyncio.AbstractEventLoop, dict[tuple[Any, ...], asyncio.Lock]
] = WeakKeyDictionary()


def _get_singleflight_lock(lock_key: tuple[Any, ...]) -> asyncio.Lock:
    """Return a per-event-loop `asyncio.Lock` for singleflight cold-miss coalescing."""
    loop = asyncio.get_running_loop()
    with _MULTI_READ_CACHE_LOCK:
        loop_locks = _SINGLEFLIGHT_LOOP_LOCKS.get(loop)
        if loop_locks is None:
            loop_locks = {}
            _SINGLEFLIGHT_LOOP_LOCKS[loop] = loop_locks
        lock = loop_locks.get(lock_key)
        if lock is None:
            lock = asyncio.Lock()
            loop_locks[lock_key] = lock
        return lock


def invalidate_review_workbench_cache() -> None:
    """Clear the multi-workspace read cache and practice-init memoization."""
    with _MULTI_READ_CACHE_LOCK:
        _MULTI_READ_CACHE.clear()
        _WS_PATHS_CACHE.clear()
        _WS_LAYOUTS_CACHE.clear()
        _LEARNING_DIR_HAS_JSON_CACHE.clear()
        _MULTI_FSRS_WEIGHTS_CACHE.clear()


def _fast_file_signature(path: Path) -> tuple[int, int, int, int] | None:
    """Stat-based `(mtime_ns, size, wal_mtime_ns, wal_size)` without `Path.resolve()` syscalls."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    try:
        wst = os.stat(f"{path}-wal")
        return (
            st.st_mtime_ns,
            st.st_size,
            wst.st_mtime_ns if wst.st_size > 0 else 0,
            wst.st_size,
        )
    except OSError:
        return (st.st_mtime_ns, st.st_size, 0, 0)


def _initialize_practice_cached(conn: sqlite3.Connection, db_path: Path) -> None:
    """Run `initialize_practice(conn)` once per `(db_path, st_ino, st_mtime_ns, st_size)`."""
    try:
        key = str(db_path)
        st = os.stat(db_path)
        sig = (int(st.st_ino), int(st.st_mtime_ns), int(st.st_size))
    except OSError:
        initialize_practice(conn)
        return
    if sig[2] > 0:
        with _PRACTICE_INIT_LOCK:
            if _PRACTICE_INIT_CACHE.get(key) == sig:
                return
    initialize_practice(conn)
    try:
        st_after = os.stat(db_path)
        sig_after = (int(st_after.st_ino), int(st_after.st_mtime_ns), int(st_after.st_size))
        if sig_after[2] > 0:
            with _PRACTICE_INIT_LOCK:
                _PRACTICE_INIT_CACHE[key] = sig_after
    except OSError:
        pass


async def _read_workspace_indexes_concurrent(
    reader_for_ws,
    *,
    max_concurrency: int = 4,
    layouts: tuple[tuple[str, str, Any, Path, Path, Path], ...] | None = None,
) -> tuple[list[Any], list[str]]:
    """Concurrently read active workspaces with bounded Semaphore(4) into pre-indexed slots."""
    from deeptutor.services.workspace.context import workspace_context

    resolved_layouts = layouts if layouts is not None else _resolve_workspace_store_layouts()
    slots: list[Any] = [None] * len(resolved_layouts)
    unavail_slots: list[str | None] = [None] * len(resolved_layouts)
    sem = asyncio.Semaphore(max(1, int(max_concurrency)))

    async def _run_slot(
        idx: int, ws_id: str, ws_name: str, scope: Any, db_p: Path, learning_dir: Path
    ) -> None:
        async with sem:
            try:
                ctx_target = scope if scope is not None else ws_id
                with workspace_context(ctx_target):
                    slots[idx] = await reader_for_ws(ws_id, ws_name, db_p, learning_dir)
            except Exception:  # noqa: BLE001
                logger.warning(
                    "Workspace navigation index unavailable: %s", ws_id, exc_info=True
                )
                unavail_slots[idx] = ws_id

    await asyncio.gather(
        *(
            _run_slot(i, ws_id, ws_name, scope, db_p, l_dir)
            for i, (ws_id, ws_name, scope, db_p, _ldb_p, l_dir) in enumerate(resolved_layouts)
        )
    )
    results = [item for item in slots if item is not None]
    unavailable = [ws for ws in unavail_slots if ws is not None]
    return results, unavailable


def _load_m0_micro_pack_summary(subject_id: str) -> dict[str, Any] | None:
    """Lazy M0 micro-pack metadata summary for SubjectDiagnosisResponse.kpis."""
    try:
        from deeptutor.learning.stem_placement import load_m0_micro_pack

        pack = load_m0_micro_pack(subject_id)
    except Exception:
        return None
    if not pack:
        return None
    items = pack.get("items") or []
    return {
        "subject_id": str(pack.get("subject_id") or subject_id),
        "item_count": len(items),
        "total_est_minutes": int(pack.get("total_est_minutes") or 0),
        "pack_ids": [str(it.get("m0_pack_id") or "") for it in items if isinstance(it, dict)],
    }


def _honest_mastery_pct(
    m_sum: float, covered_kcs: int, total_kcs: int
) -> tuple[int | None, int | None]:
    """Return `(avg_mastery_pct, covered_avg_mastery_pct)` bounded to `[0, 100]`."""
    if covered_kcs <= 0:
        return None, None
    covered_avg = min(100, max(0, int(round((m_sum / covered_kcs) * 100.0))))
    if total_kcs <= 0:
        return None, covered_avg
    avg = min(100, max(0, int(round((m_sum / total_kcs) * 100.0))))
    return avg, covered_avg


def _resolve_zone(timezone: str) -> ZoneInfo:
    try:
        return ZoneInfo(str(timezone or "UTC").strip() or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def _resolve_workspace_store_layouts() -> tuple[tuple[str, str, Any, Path, Path, Path], ...]:
    """Resolve and cache `(ws_id, ws_name, scope, session_db_path, learning_db_path, learning_dir)` without opening SQLite stores."""
    import sys

    from deeptutor.learning import storage as learning_storage
    from deeptutor.multi_user.paths import get_account_path_service
    from deeptutor.services.workspace import get_content_workspace_service
    from deeptutor.services.workspace.context import WorkspaceScope, workspace_context

    svc = get_content_workspace_service()
    catalog_path = Path(svc._catalog_file())
    cat_sig = _fast_file_signature(catalog_path)
    account = get_account_path_service()
    if "deeptutor.services.session" in sys.modules:
        from deeptutor.services.session import get_sqlite_session_store
        from deeptutor.services.session import sqlite_store as ss_mod

        is_default_session_fn = get_sqlite_session_store is ss_mod.get_sqlite_session_store
        session_fn_key = id(get_sqlite_session_store)
    else:
        get_sqlite_session_store = None  # type: ignore[assignment]
        is_default_session_fn = True
        session_fn_key = 0
    cache_key = (
        id(svc),
        id(learning_storage.LearningStore),
        session_fn_key,
        str(account.workspace_root),
        str(catalog_path),
        cat_sig,
    )
    with _MULTI_READ_CACHE_LOCK:
        cached = _WS_LAYOUTS_CACHE.get(cache_key)
        if cached is not None:
            return cached

    is_single_fn = getattr(svc, "is_single_workspace_mode", None)
    if callable(is_single_fn) and is_single_fn():
        rows_by_id = {}
    else:
        catalog = None
        if os.path.isfile(catalog_path) and hasattr(svc, "_catalog"):
            try:
                raw_cat = svc._catalog()
                if raw_cat:
                    catalog = raw_cat
            except Exception:
                catalog = None
        if catalog is None:
            catalog = svc.list_workspaces()
        rows_by_id = {
            str(row["workspace_id"]): row
            for row in catalog
            if row.get("kind") == "workspace" and not row.get("archived")
        }
    ids = ["", *rows_by_id.keys()]
    resolved: list[tuple[str, str, Any, Path, Path, Path]] = []
    for ws_id in dict.fromkeys(ids):
        try:
            if not is_default_session_fn:
                with workspace_context(ws_id):
                    db_p = Path(get_sqlite_session_store().db_path)
                    lstore = learning_storage.LearningStore()
                    ldb_p = Path(lstore.db_path)
                    learning_dir = ldb_p.parent.parent if ldb_p.parent.name == "mastery" else ldb_p.parent
                ws_name = "" if not ws_id else str(rows_by_id[ws_id].get("display_name") or "")
                resolved.append((ws_id, ws_name, None, db_p, ldb_p, learning_dir))
                continue
            if not ws_id:
                ws_name = ""
                scope = WorkspaceScope("", account.workspace_root, account.get_workspace_dir())
                db_p = account.get_chat_history_db()
                learning_dir = account.get_workspace_dir() / "learning"
            else:
                row = rows_by_id[ws_id]
                ws_name = str(row.get("display_name") or "")
                raw_path = str(row.get("path") or "").strip()
                if raw_path:
                    ws_root = Path(raw_path)
                    scope = WorkspaceScope(ws_id, account.workspace_root, ws_root, False)
                    private_user = ws_root / ".deeptutor" / "data" / "user"
                    db_p = private_user / "chat_history.db"
                    learning_dir = private_user / "workspace" / "learning"
                else:
                    scope = None
                    if get_sqlite_session_store is None:
                        from deeptutor.services.session import get_sqlite_session_store as _get_ss
                    else:
                        _get_ss = get_sqlite_session_store
                    with workspace_context(ws_id):
                        db_p = Path(_get_ss().db_path)
                        lstore = learning_storage.LearningStore()
                        ldb_p = Path(lstore.db_path)
                        learning_dir = ldb_p.parent.parent if ldb_p.parent.name == "mastery" else ldb_p.parent
                    resolved.append((ws_id, ws_name, scope, db_p, ldb_p, learning_dir))
                    continue

            ldb_v2 = learning_dir / "mastery" / "mastery.sqlite3"
            ldb_v1 = learning_dir / "mastery.sqlite3"
            ldb_p = ldb_v1 if (not os.path.exists(ldb_v2) and os.path.exists(ldb_v1)) else ldb_v2
            resolved.append((ws_id, ws_name, scope, db_p, ldb_p, learning_dir))
        except Exception:  # noqa: BLE001
            continue

    resolved_tuple = tuple(resolved)
    post_key = (
        id(svc),
        id(learning_storage.LearningStore),
        id(get_sqlite_session_store),
        str(account.workspace_root),
        str(catalog_path),
        _fast_file_signature(catalog_path),
    )
    path_tuple = tuple((ws_id, db_p, ldb_p) for ws_id, _wn, _sc, db_p, ldb_p, _ld in resolved_tuple)
    with _MULTI_READ_CACHE_LOCK:
        _WS_LAYOUTS_CACHE[cache_key] = resolved_tuple
        _WS_LAYOUTS_CACHE[post_key] = resolved_tuple
        _WS_PATHS_CACHE[(id(svc), id(learning_storage.LearningStore), str(catalog_path), cat_sig)] = path_tuple
        _WS_PATHS_CACHE[(id(svc), id(learning_storage.LearningStore), str(catalog_path), post_key[4])] = path_tuple
    return resolved_tuple


def _resolve_workspace_store_paths() -> tuple[tuple[str, Path, Path], ...]:
    """Resolve and cache `(ws_id, session_db_path, learning_db_path)` per workspace catalog signature."""
    return tuple(
        (ws_id, db_p, ldb_p)
        for ws_id, _wn, _sc, db_p, ldb_p, _ld in _resolve_workspace_store_layouts()
    )


def _workspace_db_signatures(
    layouts: tuple[tuple[str, str, Any, Path, Path, Path], ...] | None = None,
) -> tuple[Any, ...]:
    """Compute cheap stat-based signatures for all active workspaces to auto-invalidate TTL cache."""
    try:
        if layouts is not None:
            return tuple(
                (ws_id, str(db_p), _fast_file_signature(db_p), _fast_file_signature(ldb_p))
                for ws_id, _wn, _sc, db_p, ldb_p, _ld in layouts
            )
        entries = _resolve_workspace_store_paths()
        return tuple(
            (ws_id, str(db_p), _fast_file_signature(db_p), _fast_file_signature(ldb_p))
            for ws_id, db_p, ldb_p in entries
        )
    except Exception:  # noqa: BLE001
        return ()


def _cache_scope_identity() -> tuple[str, tuple[str, ...] | None, set[str] | None]:
    try:
        from deeptutor.multi_user.context import current_account_id
        from deeptutor.multi_user.learning_access import assigned_reading_material_ids

        acc = str(current_account_id() or "")
        allowed = assigned_reading_material_ids()
        return acc, (tuple(sorted(allowed)) if allowed is not None else None), allowed
    except Exception:  # noqa: BLE001
        return "", None, None


def _encode_cursor(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _decode_cursor(cursor: str | None) -> dict[str, Any] | None:
    clean = str(cursor or "").strip()
    if not clean:
        return None
    try:
        padded = clean + "=" * (-len(clean) % 4)
        data = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:  # noqa: BLE001
        return None


def _safe_json_loads(raw: Any, default: Any) -> Any:
    if raw is None or raw == "":
        return default
    if isinstance(raw, type(default)):
        return raw
    try:
        parsed = json.loads(str(raw))
        return parsed if isinstance(parsed, type(default)) else default
    except (TypeError, ValueError):
        return default


def _lookup_misconception_meta(code: str, *, language: str = "zh") -> tuple[str, str, str]:
    """Return `(tag, bridge, prerequisite_atlas_id)` for a canonical misconception code."""
    clean = str(code or "").strip()
    if not clean:
        return "", "", ""
    try:
        from .misconceptions import MISCONCEPTION_TAXONOMY

        info = MISCONCEPTION_TAXONOMY.get(clean)
        if isinstance(info, dict):
            zh = str(language or "zh").lower().startswith("zh")
            tag = str(info.get("tag_zh" if zh else "tag_en") or info.get("tag_zh") or clean)
            bridge = str(info.get("bridge_zh" if zh else "bridge_en") or info.get("bridge_zh") or "")
            prereq = str(info.get("prerequisite_atlas_id") or "")
            return tag, bridge, prereq
    except Exception:  # noqa: BLE001
        pass
    return clean, "", ""


_STATIC_ATLAS_SUMMARIES_CACHE: dict[str, dict[str, Any]] | None = None
_STATIC_ATLAS_SUMMARIES_LOCK = threading.Lock()
_STATIC_SUBJECT_KC_CF_CACHE: dict[str, dict[str, tuple[str, str, str]]] = {}
_STATIC_V1_TO_V2_CACHE: dict[str, list[str]] | None = None
_MULTI_FSRS_WEIGHTS_CACHE: dict[Any, tuple[float, tuple[float, ...]]] = {}
_MULTI_FSRS_WEIGHTS_TTL_S = 15.0


def _get_static_v1_to_v2_map() -> dict[str, list[str]]:
    """Read `atlas/legacy_v1_alias_map.json` once without importing `atlas/__init__.py`."""
    global _STATIC_V1_TO_V2_CACHE
    if _STATIC_V1_TO_V2_CACHE is not None:
        return _STATIC_V1_TO_V2_CACHE
    with _STATIC_ATLAS_SUMMARIES_LOCK:
        if _STATIC_V1_TO_V2_CACHE is not None:
            return _STATIC_V1_TO_V2_CACHE
        alias_path = Path(__file__).resolve().parents[2] / "learning" / "atlas" / "legacy_v1_alias_map.json"
        out: dict[str, list[str]] = {}
        if alias_path.is_file():
            try:
                raw = json.loads(alias_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    v1_map = raw.get("v1_to_v2")
                    if not isinstance(v1_map, dict):
                        v1_map = raw
                    for v1_id, v2_ids in v1_map.items():
                        clean_v1 = str(v1_id or "").strip()
                        if clean_v1 and isinstance(v2_ids, list):
                            cleaned = [str(v or "").strip() for v in v2_ids if str(v or "").strip()]
                            if cleaned:
                                out[clean_v1] = cleaned
            except (OSError, json.JSONDecodeError):
                pass
        _STATIC_V1_TO_V2_CACHE = out
        return out


def _resolve_multi_fsrs_weights(
    layouts: tuple[tuple[str, str, Any, Path, Path, Path], ...],
    db_sigs: Any,
) -> tuple[float, ...]:
    """Compute shared active FSRS weights across pre-resolved workspace layouts without rescanning `list_workspaces()`."""
    now_mono = time.monotonic()
    with _MULTI_READ_CACHE_LOCK:
        cached = _MULTI_FSRS_WEIGHTS_CACHE.get(db_sigs)
        if cached is not None and now_mono <= cached[0]:
            return cached[1]

    from deeptutor.learning.scheduler import DEFAULT_FSRS_WEIGHTS

    best_ts = -1.0
    best_weights: tuple[float, ...] | None = None
    best_is_reset = False
    seen_paths: set[str] = set()
    read_personalized_fn = None
    normalize_weights_fn = None

    for _, _, _, db_path, _, _ in layouts:
        abs_str = os.path.abspath(db_path)
        if abs_str in seen_paths or not os.path.isfile(abs_str):
            continue
        seen_paths.add(abs_str)
        try:
            ro_uri = Path(abs_str).as_uri() + "?mode=ro"
            with open_sqlite(ro_uri, uri=True, timeout=2.0) as rconn:
                has_tbl = rconn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_personalized_fsrs'"
                ).fetchone()
                if has_tbl is None:
                    continue
                if rconn.execute("SELECT 1 FROM practice_personalized_fsrs LIMIT 1").fetchone() is None:
                    continue
                if read_personalized_fn is None:
                    from deeptutor.learning.scheduler import normalize_fsrs_weights
                    from deeptutor.services.cognition.store import _read_personalized_fsrs_row

                    read_personalized_fn = _read_personalized_fsrs_row
                    normalize_weights_fn = normalize_fsrs_weights
                prof = read_personalized_fn(rconn, normalize_weights_fn)
        except Exception:  # noqa: BLE001
            continue
        if prof is None:
            continue
        if not (prof["reset"] or prof["weights"] is not None or prof["fitted_at"] > 0.0):
            continue
        pts = float(prof["fitted_at"])
        if pts > best_ts:
            best_ts = pts
            best_is_reset = bool(prof["reset"])
            best_weights = None if best_is_reset else prof["weights"]
        elif pts == best_ts:
            if best_is_reset:
                continue
            if prof["reset"]:
                best_is_reset = True
                best_weights = None
            elif best_weights is None and prof["weights"] is not None:
                best_weights = prof["weights"]

    if best_is_reset:
        result = DEFAULT_FSRS_WEIGHTS
    elif best_weights is not None:
        result = best_weights
    else:
        result = DEFAULT_FSRS_WEIGHTS

    with _MULTI_READ_CACHE_LOCK:
        _MULTI_FSRS_WEIGHTS_CACHE[db_sigs] = (time.monotonic() + _MULTI_FSRS_WEIGHTS_TTL_S, result)
    return result


def clear_static_atlas_caches() -> None:
    """Invalidate cached static atlas summaries & per-subject KC maps on pack mount/unmount."""
    global _STATIC_ATLAS_SUMMARIES_CACHE
    with _STATIC_ATLAS_SUMMARIES_LOCK:
        _STATIC_ATLAS_SUMMARIES_CACHE = None
        _STATIC_SUBJECT_KC_CF_CACHE.clear()


def _resolve_mounted_subject_plan_path(subject_id: str) -> Path | None:
    """Locate ``subjects/<sid>/curriculum_plan.json`` in mounted on-demand atlas packs without importing ``atlas/__init__.py``."""
    sid = str(subject_id or "").strip()
    if not sid or "/" in sid or "\\" in sid or ".." in sid:
        return None
    try:
        from deeptutor.learning.atlas.pack_manager import get_default_packs_root

        packs_root = get_default_packs_root()
    except Exception:
        return None
    index_path = packs_root / "installed.json"
    if not index_path.is_file():
        return None
    try:
        raw = json.loads(index_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(raw, dict):
        return None
    packs_map = raw.get("packs") if isinstance(raw.get("packs"), dict) else raw
    rec = packs_map.get(sid) if isinstance(packs_map, dict) else None
    if not isinstance(rec, dict):
        return None
    candidates: list[Path] = []
    active_raw = str(rec.get("active_dir") or "").strip()
    if active_raw:
        candidates.append(Path(active_raw))
    ver = str(rec.get("version") or "").strip()
    if ver and "/" not in ver and "\\" not in ver and ".." not in ver:
        candidates.append(packs_root / "packs" / sid / ver)
    for base in candidates:
        cand = base / "subjects" / sid / "curriculum_plan.json"
        if cand.is_file():
            return cand
    return None


def _get_static_subject_kc_cf_map(subject_id: str) -> dict[str, tuple[str, str, str]]:
    """Load `(subject_id, module_id, atlas_kc_id)` for ONE subject directly from JSON without importing `atlas/__init__.py`."""
    sid = str(subject_id or "").strip()
    if not sid:
        return {}
    with _STATIC_ATLAS_SUMMARIES_LOCK:
        cached = _STATIC_SUBJECT_KC_CF_CACHE.get(sid)
        if cached is not None:
            return cached

    atlas_dir = Path(__file__).resolve().parents[2] / "learning" / "atlas"
    idx_path = atlas_dir / "stem_atlas_index.json"
    mounted_plan = _resolve_mounted_subject_plan_path(sid)
    plan_path = mounted_plan if mounted_plan is not None else (atlas_dir / "subjects" / sid / "curriculum_plan.json")
    if mounted_plan is None and idx_path.is_file():
        try:
            idx = json.loads(idx_path.read_text(encoding="utf-8"))
            meta = (idx.get("subjects") or {}).get(sid)
            if isinstance(meta, dict) and meta.get("curriculum_plan"):
                plan_path = atlas_dir / str(meta["curriculum_plan"])
        except (OSError, json.JSONDecodeError):
            pass

    subj_dir = plan_path.parent
    unit_module_map: dict[str, str] = {}
    plan_raw: dict[str, Any] = {}
    if plan_path.is_file():
        try:
            loaded_plan = json.loads(plan_path.read_text(encoding="utf-8"))
            if isinstance(loaded_plan, dict):
                plan_raw = loaded_plan
                for unit in loaded_plan.get("units") or []:
                    if isinstance(unit, dict):
                        uid = str(unit.get("unit_id") or "").strip()
                        mid = str(unit.get("module_id") or uid).strip()
                        if uid:
                            unit_module_map[uid] = mid
        except (OSError, json.JSONDecodeError):
            pass

    items: list[dict[str, Any]] = []
    units_dir = subj_dir / "units"
    if units_dir.is_dir():
        for ufile in sorted(units_dir.glob("u*.json")):
            try:
                uraw = json.loads(ufile.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if isinstance(uraw, list):
                items.extend(x for x in uraw if isinstance(x, dict))
            elif isinstance(uraw, dict):
                sub_list = uraw.get("sub_kcs")
                if sub_list is None:
                    sub_list = uraw.get("kcs")
                if isinstance(sub_list, list):
                    items.extend(x for x in sub_list if isinstance(x, dict))
    elif isinstance(plan_raw.get("sub_kcs"), list):
        items.extend(x for x in plan_raw["sub_kcs"] if isinstance(x, dict))

    out: dict[str, tuple[str, str, str]] = {}
    for item in items:
        kc_id = str(item.get("sub_kc_id") or item.get("atlas_kc_id") or "").strip()
        if not kc_id:
            continue
        uid = str(item.get("unit_id") or "").strip()
        mod_id = str(item.get("module_id") or unit_module_map.get(uid) or uid).strip()
        val = (sid, mod_id, kc_id)
        out[kc_id.casefold()] = val
        for v1_id in item.get("legacy_v1_kc_ids") or ():
            clean_v1 = str(v1_id or "").strip()
            if clean_v1:
                out.setdefault(clean_v1.casefold(), val)

    with _STATIC_ATLAS_SUMMARIES_LOCK:
        _STATIC_SUBJECT_KC_CF_CACHE[sid] = out
    return out


def _get_static_atlas_summaries_fast() -> dict[str, dict[str, Any]]:
    """Read `stem_atlas_index.json` + `<subject>/curriculum_plan.json` without importing `atlas/__init__.py`."""
    global _STATIC_ATLAS_SUMMARIES_CACHE
    if _STATIC_ATLAS_SUMMARIES_CACHE is not None:
        return _STATIC_ATLAS_SUMMARIES_CACHE
    with _STATIC_ATLAS_SUMMARIES_LOCK:
        if _STATIC_ATLAS_SUMMARIES_CACHE is not None:
            return _STATIC_ATLAS_SUMMARIES_CACHE
        atlas_dir = Path(__file__).resolve().parents[2] / "learning" / "atlas"
        idx_path = atlas_dir / "stem_atlas_index.json"
        if not idx_path.is_file():
            return {}
        try:
            idx = json.loads(idx_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        out: dict[str, dict[str, Any]] = {}
        for sid, meta in (idx.get("subjects") or {}).items():
            if not isinstance(meta, dict):
                continue
            mounted_plan = _resolve_mounted_subject_plan_path(str(sid))
            plan_rel = str(meta.get("curriculum_plan") or f"subjects/{sid}/curriculum_plan.json")
            plan_path = mounted_plan if mounted_plan is not None else (atlas_dir / plan_rel)
            mods: list[dict[str, Any]] = []
            name_zh = str(meta.get("name_zh") or sid)
            name_en = str(meta.get("name_en") or sid)
            grade_band = str(meta.get("grade_band") or "high_school")
            if plan_path.is_file():
                try:
                    plan_raw = json.loads(plan_path.read_text(encoding="utf-8"))
                    if isinstance(plan_raw, dict):
                        name_zh = str(plan_raw.get("name_zh") or name_zh)
                        name_en = str(plan_raw.get("name_en") or name_en)
                        grade_band = str(plan_raw.get("grade_band") or grade_band)
                        for unit in plan_raw.get("units") or []:
                            if not isinstance(unit, dict):
                                continue
                            mod_id = str(unit.get("module_id") or unit.get("unit_id") or "").strip()
                            if not mod_id:
                                continue
                            kc_tiers = unit.get("kc_tiers")
                            if isinstance(kc_tiers, dict):
                                m_tot = sum(len(v) for v in kc_tiers.values() if isinstance(v, list))
                            elif isinstance(unit.get("kc_ids"), list):
                                m_tot = len(unit["kc_ids"])
                            else:
                                m_tot = int(unit.get("sub_kc_count") or 0)
                            mods.append(
                                {
                                    "module_id": mod_id,
                                    "name_zh": str(unit.get("name_zh") or mod_id),
                                    "order": int(unit.get("order") or 0),
                                    "total_kcs": int(m_tot),
                                }
                            )
                        mods.sort(key=lambda m: (m["order"], m["module_id"]))
                except (OSError, json.JSONDecodeError):
                    pass
            total_kcs = sum(int(m["total_kcs"]) for m in mods) or int(meta.get("sub_kc_count") or 0)
            out[str(sid)] = {
                "subject_id": str(sid),
                "name_zh": name_zh,
                "name_en": name_en,
                "grade_band": grade_band,
                "total_kcs": total_kcs,
                "modules": mods,
            }
        _STATIC_ATLAS_SUMMARIES_CACHE = out
        return out


def _resolve_atlas_registry() -> Any | None:
    try:
        from deeptutor.learning.atlas.loader import get_atlas_registry

        return get_atlas_registry()
    except Exception:  # noqa: BLE001
        return None


_DEFAULT_RESOLVE_ATLAS_REGISTRY = _resolve_atlas_registry


def _lookup_atlas_subject(registry: Any | None, subject_id: str) -> Any | None:
    if registry is None or not subject_id:
        return None
    fn = getattr(registry, "get_subject_or_none", None)
    if callable(fn):
        return fn(subject_id)
    try:
        return registry.get_subject(subject_id)
    except KeyError:
        return None


def _get_kc_by_id_cf(registry: Any | None) -> dict[str, Any]:
    if registry is None:
        return {}
    fn = getattr(registry, "get_kc_by_id_cf", None)
    if callable(fn):
        return fn()
    return {kc.atlas_kc_id.casefold(): kc for kc in registry.iter_all_kcs()}


def _infer_subject_id_from_kc(
    registry: Any | None,
    kc_id: str,
    domain_tag: str = "",
    canonical_slug: str = "",
) -> str:
    """Infer subject_id cheaply from domain_tag, dotted KC prefix, or in-memory v1->v2 map."""
    dtag = str(domain_tag or "").strip()
    if dtag.startswith("stem_atlas:"):
        cand = dtag[len("stem_atlas:") :].strip()
        if cand:
            return cand
    subject_dirs = getattr(registry, "_subject_dirs", None) if registry is not None else None
    for raw_val in (kc_id, canonical_slug):
        val = str(raw_val or "").strip()
        if "." in val:
            prefix = val.split(".", 1)[0].strip()
            if prefix in STEM_SUBJECT_GRADE_BAND or (
                isinstance(subject_dirs, dict) and prefix in subject_dirs
            ):
                return prefix
    v1_map = (
        getattr(registry, "_v1_to_v2", None)
        if registry is not None
        else _get_static_v1_to_v2_map()
    )
    if isinstance(v1_map, dict):
        for raw_val in (kc_id, canonical_slug):
            val = str(raw_val or "").strip()
            if not val:
                continue
            for v2_id in v1_map.get(val, ()):
                if "." in v2_id:
                    prefix = v2_id.split(".", 1)[0].strip()
                    if prefix in STEM_SUBJECT_GRADE_BAND or (
                        isinstance(subject_dirs, dict) and prefix in subject_dirs
                    ):
                        return prefix
    return ""


def _build_subject_kc_cf_map(registry: Any | None, subject_id: str) -> dict[str, Any]:
    """Load at most ONE subject and return its `{casefold_id: AtlasKcSpec}` lookup map."""
    if registry is None or not subject_id:
        return {}
    subj = _lookup_atlas_subject(registry, subject_id)
    if subj is None:
        return {}
    subject_kcs = getattr(registry, "_subject_kcs", None)
    if isinstance(subject_kcs, dict) and subject_id in subject_kcs:
        kcs = subject_kcs.get(subject_id, ())
    elif hasattr(registry, "iter_subject_kcs"):
        try:
            kcs = registry.iter_subject_kcs(subject_id)
        except KeyError:
            kcs = ()
    else:
        kcs = ()
    out: dict[str, Any] = {}
    for kc in kcs:
        out[kc.atlas_kc_id.casefold()] = kc
        for v1_id in getattr(kc, "legacy_v1_kc_ids", None) or ():
            clean_v1 = str(v1_id or "").strip()
            if clean_v1:
                out.setdefault(clean_v1.casefold(), kc)
    return out


def _lookup_atlas_kc_lazy(
    registry: Any | None,
    kc_id: str,
    *,
    target_subject_id: str = "",
    domain_tag: str = "",
    canonical_slug: str = "",
    local_cf: dict[str, Any] | None = None,
) -> Any | None:
    """Resolve a KC without ever triggering `_ensure_all_subjects_loaded()`."""
    if registry is None or not kc_id:
        return None
    clean = str(kc_id).strip()
    if not clean:
        return None
    cf = clean.casefold()
    if local_cf and cf in local_cf:
        return local_cf[cf]
    # Non-v2 / mock test registries without lazy `_subject_dirs`: keep original lookup
    if not hasattr(registry, "_subject_dirs"):
        return _lookup_atlas_kc(registry, clean)
    loaded_kcs = getattr(registry, "_kcs", None)
    if isinstance(loaded_kcs, dict) and clean in loaded_kcs:
        return loaded_kcs[clean]
    cand_sid = _infer_subject_id_from_kc(
        registry, clean, domain_tag=domain_tag, canonical_slug=canonical_slug
    ) or str(target_subject_id or "").strip()
    if cand_sid:
        _lookup_atlas_subject(registry, cand_sid)
        if isinstance(loaded_kcs, dict) and clean in loaded_kcs:
            return loaded_kcs[clean]
        subject_kcs = getattr(registry, "_subject_kcs", None)
        if isinstance(subject_kcs, dict):
            for kc in subject_kcs.get(cand_sid, ()):
                if kc.atlas_kc_id.casefold() == cf:
                    return kc
                for v1_id in getattr(kc, "legacy_v1_kc_ids", None) or ():
                    if str(v1_id or "").strip().casefold() == cf:
                        return kc
    v1_map = getattr(registry, "_v1_to_v2", None)
    if isinstance(v1_map, dict) and clean in v1_map:
        for v2_id in v1_map[clean]:
            if "." in v2_id:
                sid = v2_id.split(".", 1)[0].strip()
                if sid:
                    _lookup_atlas_subject(registry, sid)
                    if isinstance(loaded_kcs, dict) and v2_id in loaded_kcs:
                        return loaded_kcs[v2_id]
    return None


def _lookup_atlas_kc(registry: Any | None, kc_id: str) -> Any | None:
    if registry is None or not kc_id:
        return None
    clean = str(kc_id).strip()
    if not clean:
        return None
    if hasattr(registry, "_subject_dirs"):
        return _lookup_atlas_kc_lazy(registry, clean)
    try:
        return registry.get_kc(clean)
    except KeyError:
        return _get_kc_by_id_cf(registry).get(clean.casefold())


def _is_minted_kc_id(value: str) -> bool:
    clean = str(value or "").strip().casefold()
    return clean.startswith("kc_") and len(clean) >= 8


def _load_kc_resolution_maps(
    conn: sqlite3.Connection,
    registry: Any | None,
    *,
    target_subject_id: str = "",
) -> tuple[dict[str, str], dict[str, str]]:
    """Build `(alias_to_canonical, display_names)` maps keyed by `casefold()` KC ID.

    Resolves minted `kc_*` hashes back to canonical Atlas KC IDs (or merged target KCs)
    and human-readable display names via `cognitive_kcs`, `kc_aliases`, and `kc_objective_links`
    without triggering a full 10-subject Atlas load.
    """
    local_cf = _build_subject_kc_cf_map(registry, target_subject_id) if target_subject_id else {}
    alias_to_canonical: dict[str, str] = {}
    display_names: dict[str, str] = {}
    existing_tables = {
        str(r[0])
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name IN ('cognitive_kcs', 'kc_aliases', 'kc_objective_links')"
        ).fetchall()
    }

    if "cognitive_kcs" in existing_tables:
        ck_cols = {
            str(r[1])
            for r in conn.execute("PRAGMA table_info(cognitive_kcs)").fetchall()
        }
        sel_cols = [
            c
            for c in (
                "kc_id",
                "canonical_slug",
                "display_name",
                "label",
                "domain_tag",
                "merged_into_kc_id",
                "status",
                "deleted_at",
            )
            if c in ck_cols
        ]
        if "kc_id" in ck_cols and sel_cols:
            where_ck = "WHERE deleted_at IS NULL" if "deleted_at" in ck_cols else ""
            ck_rows = conn.execute(
                f"SELECT {', '.join(sel_cols)} FROM cognitive_kcs {where_ck}"  # nosec B608
            ).fetchall()
            merged_map: dict[str, str] = {}
            if "merged_into_kc_id" in ck_cols:
                for row in ck_rows:
                    cid = str(row["kc_id"] or "").strip()
                    tgt = str(row["merged_into_kc_id"] or "").strip()
                    if cid and tgt:
                        merged_map[cid.casefold()] = tgt

            def _follow_merged(cid_val: str) -> str:
                cur = cid_val
                seen: set[str] = set()
                while cur and cur.casefold() in merged_map and cur.casefold() not in seen and len(seen) < 8:
                    seen.add(cur.casefold())
                    cur = merged_map[cur.casefold()]
                return cur

            for row in ck_rows:
                cid = str(row["kc_id"] or "").strip()
                if not cid:
                    continue
                canon = _follow_merged(cid)
                slug = str(row["canonical_slug"] or "").strip() if "canonical_slug" in ck_cols else ""
                dtag = str(row["domain_tag"] or "").strip() if "domain_tag" in ck_cols else ""
                dname = (
                    str(row["display_name"] or "").strip()
                    if "display_name" in ck_cols
                    else (str(row["label"] or "").strip() if "label" in ck_cols else "")
                )
                if canon and canon.casefold() != cid.casefold():
                    alias_to_canonical[cid.casefold()] = canon

                aspec = (
                    _lookup_atlas_kc_lazy(
                        registry,
                        canon,
                        target_subject_id=target_subject_id,
                        domain_tag=dtag,
                        canonical_slug=slug,
                        local_cf=local_cf,
                    )
                    or (
                        _lookup_atlas_kc_lazy(
                            registry,
                            slug,
                            target_subject_id=target_subject_id,
                            domain_tag=dtag,
                            canonical_slug=slug,
                            local_cf=local_cf,
                        )
                        if slug
                        else None
                    )
                    or (
                        _lookup_atlas_kc_lazy(
                            registry,
                            dname,
                            target_subject_id=target_subject_id,
                            domain_tag=dtag,
                            local_cf=local_cf,
                        )
                        if dname
                        else None
                    )
                )
                if aspec is not None:
                    alias_to_canonical[cid.casefold()] = aspec.atlas_kc_id
                    if canon and canon.casefold() != aspec.atlas_kc_id.casefold():
                        alias_to_canonical[canon.casefold()] = aspec.atlas_kc_id
                    display_names[cid.casefold()] = aspec.name_zh
                    display_names[aspec.atlas_kc_id.casefold()] = aspec.name_zh
                elif dname and not _is_minted_kc_id(dname):
                    display_names.setdefault(cid.casefold(), dname)
                    if canon:
                        display_names.setdefault(canon.casefold(), dname)

    if "kc_aliases" in existing_tables:
        ka_cols = {
            str(r[1])
            for r in conn.execute("PRAGMA table_info(kc_aliases)").fetchall()
        }
        kc_col = (
            "kc_id"
            if "kc_id" in ka_cols
            else ("canonical_kc_id" if "canonical_kc_id" in ka_cols else "")
        )
        alias_col = (
            "alias_norm"
            if "alias_norm" in ka_cols
            else ("alias" if "alias" in ka_cols else "")
        )
        canon_col = "canonical_kc_id" if "canonical_kc_id" in ka_cols else ""
        dname_col = "display_name" if "display_name" in ka_cols else ""
        sel_ka = [c for c in dict.fromkeys([kc_col, alias_col, canon_col, dname_col]) if c]
        if sel_ka:
            for row in conn.execute(
                f"SELECT {', '.join(sel_ka)} FROM kc_aliases"  # nosec B608
            ).fetchall():
                kid_val = str(row[kc_col] or "").strip() if kc_col else ""
                alias_val = str(row[alias_col] or "").strip() if alias_col else ""
                canon_val = str(row[canon_col] or "").strip() if canon_col else ""
                dname_val = str(row[dname_col] or "").strip() if dname_col else ""

                if alias_val:
                    aspec = _lookup_atlas_kc_lazy(
                        registry, alias_val, target_subject_id=target_subject_id, local_cf=local_cf
                    )
                    if aspec is not None and kid_val:
                        alias_to_canonical.setdefault(kid_val.casefold(), aspec.atlas_kc_id)
                        display_names[kid_val.casefold()] = aspec.name_zh
                        display_names[aspec.atlas_kc_id.casefold()] = aspec.name_zh

                if canon_val and not _is_minted_kc_id(canon_val):
                    aspec = _lookup_atlas_kc_lazy(
                        registry, canon_val, target_subject_id=target_subject_id, local_cf=local_cf
                    )
                    target = aspec.atlas_kc_id if aspec is not None else canon_val
                    for src in (kid_val, alias_val):
                        if src and src.casefold() != target.casefold():
                            alias_to_canonical.setdefault(src.casefold(), target)
                            if aspec is not None:
                                display_names[src.casefold()] = aspec.name_zh

                if kid_val and not _is_minted_kc_id(kid_val):
                    aspec = _lookup_atlas_kc_lazy(
                        registry, kid_val, target_subject_id=target_subject_id, local_cf=local_cf
                    )
                    target = aspec.atlas_kc_id if aspec is not None else kid_val
                    if alias_val and _is_minted_kc_id(alias_val):
                        alias_to_canonical.setdefault(alias_val.casefold(), target)
                        if aspec is not None:
                            display_names[alias_val.casefold()] = aspec.name_zh
                    if aspec is not None:
                        display_names.setdefault(target.casefold(), aspec.name_zh)

                if dname_val and not _is_minted_kc_id(dname_val):
                    for k in (kid_val, alias_val, canon_val):
                        if k:
                            display_names.setdefault(k.casefold(), dname_val)
                elif alias_val and not _is_minted_kc_id(alias_val) and kid_val and _is_minted_kc_id(kid_val):
                    display_names.setdefault(kid_val.casefold(), alias_val)

    if "kc_objective_links" in existing_tables:
        kol_cols = {
            str(r[1])
            for r in conn.execute("PRAGMA table_info(kc_objective_links)").fetchall()
        }
        if {"objective_id", "kc_id"} <= kol_cols:
            for row in conn.execute(
                "SELECT objective_id, kc_id FROM kc_objective_links"
            ).fetchall():
                obj_id = str(row["objective_id"] or "").strip()
                kid_val = str(row["kc_id"] or "").strip()
                if obj_id and kid_val:
                    aspec = _lookup_atlas_kc_lazy(
                        registry, obj_id, target_subject_id=target_subject_id, local_cf=local_cf
                    )
                    if aspec is not None:
                        alias_to_canonical.setdefault(kid_val.casefold(), aspec.atlas_kc_id)
                        display_names.setdefault(kid_val.casefold(), aspec.name_zh)
                        display_names.setdefault(aspec.atlas_kc_id.casefold(), aspec.name_zh)

    return alias_to_canonical, display_names


def _build_atlas_module_map(registry: Any | None) -> dict[str, Any]:
    if registry is None:
        return {}
    fn = getattr(registry, "get_module_map", None)
    if callable(fn):
        return fn()
    mods: dict[str, Any] = {}
    for subj in registry.iter_subjects():
        for m in subj.modules:
            mods[m.module_id] = m
    return mods


def _derive_verdict_badge(
    *,
    is_cram: bool,
    is_correct: bool | None,
    hint_level_used: int,
    answer_revealed: bool,
    self_report: bool,
    has_open_appeal: bool,
    rating: str,
) -> str:
    if is_cram:
        return "cram"
    if has_open_appeal:
        return "appealed"
    if answer_revealed:
        return "revealed"
    if self_report:
        return "self_report"
    if is_correct is False or rating == "again":
        return "wrong"
    if hint_level_used > 0:
        return "hinted"
    if is_correct is True or rating in {"good", "easy", "hard"}:
        return "independent"
    return "ungraded"


def _resolve_custom_carrier_names(
    conn: sqlite3.Connection,
    custom_subjects_meta: dict[str, dict[str, Any]],
) -> dict[str, str]:
    """Batch-resolve display names for `course:*`, `material:*`, and `category:*` groups."""
    names: dict[str, str] = {}
    course_ids = [sid[7:] for sid in custom_subjects_meta if sid.startswith("course:")]
    cat_ids = [sid[9:] for sid in custom_subjects_meta if sid.startswith("category:")]

    if course_ids:
        try:
            from deeptutor.learning.storage import LearningStore

            lstore = LearningStore()
            for cid in course_ids:
                try:
                    if lstore.exists(cid):
                        prog = lstore.load(cid)
                        if prog is not None and getattr(prog, "name", ""):
                            names[f"course:{cid}"] = str(prog.name)
                except Exception:  # noqa: BLE001
                    continue
        except Exception:  # noqa: BLE001
            pass

    if cat_ids:
        has_cat = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_categories'"
        ).fetchone()
        if has_cat:
            int_ids: list[int] = []
            for raw_cid in cat_ids:
                try:
                    int_ids.append(int(raw_cid))
                except ValueError:
                    pass
            if int_ids:
                ph = ",".join("?" for _ in int_ids)
                for crow in conn.execute(
                    f"SELECT id, name FROM notebook_categories WHERE id IN ({ph})",
                    int_ids,
                ).fetchall():
                    names[f"category:{int(crow[0])}"] = str(crow[1] or "")

    for sid, meta in custom_subjects_meta.items():
        if sid in names and names[sid]:
            continue
        fallback = str(meta.get("sample_title") or "").strip()
        if sid == "":
            names[sid] = "未归类待整理"
        elif fallback:
            names[sid] = fallback
        elif sid.startswith("material:"):
            names[sid] = sid[9:]
        elif sid.startswith("course:"):
            names[sid] = sid[7:]
        elif sid.startswith("category:"):
            names[sid] = f"分类 #{sid[9:]}"
        else:
            names[sid] = sid
    return names


def _open_learning_store_if_present(learning_dir: Path | None) -> Any | None:
    """Return a `LearningStore` only when mastery data exists on disk (or store is mocked)."""
    from deeptutor.learning import storage as learning_storage

    if learning_dir is None:
        return learning_storage.LearningStore()
    # If LearningStore was monkeypatched by a test, honor it unconditionally
    if not isinstance(learning_storage.LearningStore, type) or learning_storage.LearningStore.__name__ != "LearningStore":
        return learning_storage.LearningStore()
    v2_root = learning_dir / "mastery"
    v2_db = v2_root / "mastery.sqlite3"
    if os.path.isfile(v2_db):
        return learning_storage.LearningStore(root=v2_root)
    v1_db = learning_dir / "mastery.sqlite3"
    if os.path.isfile(v1_db):
        return learning_storage.LearningStore()
    if os.path.isdir(learning_dir):
        try:
            with os.scandir(learning_dir) as it:
                for entry in it:
                    if entry.name.endswith(".json") and not entry.name.startswith(".") and entry.is_file():
                        return learning_storage.LearningStore()
        except OSError:
            pass
    return None


def _get_subjects_overview_with_kc_mastery(
    db_path: Path,
    *,
    timezone: str = "UTC",
    now: float | None = None,
    allowed_material_ids: set[str] | None = None,
    content_workspace_id: str = "",
    run_backfill: bool = True,
    learning_dir: Path | None = None,
    _fsrs_weights: tuple[float, ...] | None = None,
) -> tuple[dict[str, Any], dict[tuple[str, str], dict[str, float]]]:
    """3-batch-SQL subjects overview + per-KC mastery map for multi-workspace deduplication."""
    from deeptutor.multi_user.learning_access import (
        assigned_reading_material_ids,
        is_learning_path_allowed,
        notebook_entry_acl_sql,
    )
    from deeptutor.services.practice.scheduler import day_bounds

    moment = time.time() if now is None else float(now)
    start, _ = day_bounds(timezone, moment)
    allowed = (
        allowed_material_ids
        if allowed_material_ids is not None
        else assigned_reading_material_ids()
    )

    import sys

    registry = None
    if (
        _resolve_atlas_registry is not _DEFAULT_RESOLVE_ATLAS_REGISTRY
        or "deeptutor.learning.atlas.loader" in sys.modules
    ):
        registry = _resolve_atlas_registry()
    backfill_pending = False
    if run_backfill and db_path.exists() and should_schedule_taxonomy_backfill(db_path):
        try:
            bf = backfill_review_taxonomy_batch(db_path, limit=500, now=moment)
            if int(bf.get("remaining") or 0) > 0:
                backfill_pending = True
            else:
                mark_taxonomy_backfill_checked(db_path)
        except Exception as exc:  # noqa: BLE001
            logger.debug("Taxonomy initial bounded backfill skipped: %s", exc)

    # Map linked mastery paths for 9-STEM subjects + custom courses
    stem_linked_path: dict[str, str] = {}
    all_paths_info: list[tuple[str, str, str]] = []  # (path_id, name, atlas_subject_id)
    try:
        lstore = _open_learning_store_if_present(learning_dir)
        if lstore is not None:
            for tid in lstore.list_all():
                if not tid or not lstore.exists(tid):
                    continue
                if not is_learning_path_allowed(tid, allowed, lstore=lstore):
                    continue
                prog = lstore.load(tid)
                if prog is None:
                    continue
                asubj = str(getattr(prog, "atlas_subject_id", "") or "").strip()
                pname = str(getattr(prog, "name", "") or tid)
                all_paths_info.append((tid, pname, asubj))
                if asubj in STEM_SUBJECT_GRADE_BAND and asubj not in stem_linked_path:
                    stem_linked_path[asubj] = tid
    except Exception as exc:  # noqa: BLE001
        logger.debug("Subjects overview Mastery Path scan skipped: %s", exc)

    # Accumulators
    card_stats_by_group: dict[tuple[str, str, str], dict[str, Any]] = {}
    r_stats_by_group: dict[tuple[str, str, str], tuple[float, int]] = {}
    custom_carriers: dict[str, dict[str, Any]] = {}
    kc_mastery_by_group: dict[tuple[str, str], dict[str, float]] = {}

    if os.path.isfile(db_path):
        with open_sqlite(db_path, timeout=8) as conn:
            conn.row_factory = sqlite3.Row
            tables_present = {
                str(r[0])
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' "
                    "AND name IN ('notebook_entries', 'practice_review_state', 'learner_kc_state')"
                ).fetchall()
            }
            has_nb = "notebook_entries" in tables_present
            if has_nb:
                has_nb_rows = conn.execute("SELECT 1 FROM notebook_entries LIMIT 1").fetchone() is not None
                if has_nb_rows:
                    has_prs = "practice_review_state" in tables_present
                    acl_sql, acl_params = notebook_entry_acl_sql(allowed, alias="n")
                    paper_guard = exclude_paper_fsrs_entry_sql(conn, alias="n")
                    nb_cols = {
                        str(r[1])
                        for r in conn.execute("PRAGMA table_info(notebook_entries)").fetchall()
                    }
                    has_tax = {"grade_band", "subject_id", "module_id"} <= nb_cols
                else:
                    has_prs = False
                    acl_sql, acl_params = "", []
                    paper_guard = "1=1"
                    has_tax = False

                # Batch SQL 1: Aggregate card/due/overdue/mistake/leech counts by taxonomy tuple
                if has_nb_rows and has_tax and has_prs:
                    grp_rows = conn.execute(
                        f"""
                        SELECT COALESCE(n.grade_band, 'custom') AS grade_band,
                               COALESCE(n.subject_id, '') AS subject_id,
                               COALESCE(n.module_id, '') AS module_id,
                               MAX(COALESCE(NULLIF(n.material_title, ''), '')) AS sample_title,
                               COUNT(*) AS total_cards,
                               COALESCE(SUM(CASE WHEN COALESCE(r.is_mistake, 0) = 1 AND COALESCE(n.resolved, 0) = 0 THEN 1 ELSE 0 END), 0) AS unresolved_mistakes,
                               COALESCE(SUM(CASE WHEN (NOT {_IS_UNSEEN_BANK_SQL}) AND {_DUE_AT_SQL} <= ? THEN 1 ELSE 0 END), 0) AS due_count,
                               COALESCE(SUM(CASE WHEN (NOT {_IS_UNSEEN_BANK_SQL}) AND {_DUE_AT_SQL} <= ? THEN 1 ELSE 0 END), 0) AS overdue_count,
                               COALESCE(SUM(CASE WHEN COALESCE(r.lapses, 0) >= 4 THEN 1 ELSE 0 END), 0) AS leech_count
                        FROM notebook_entries n
                        LEFT JOIN sessions s ON s.id = n.session_id
                        LEFT JOIN practice_review_state r ON r.entry_id = n.id
                        WHERE (n.session_id IS NULL OR s.deleted_at IS NULL)
                          AND COALESCE(r.suspended, 0) = 0
                          AND {paper_guard}
                          {acl_sql}
                        GROUP BY COALESCE(n.grade_band, 'custom'), COALESCE(n.subject_id, ''), COALESCE(n.module_id, '')
                        """,  # nosec B608
                        [moment, start, *acl_params],
                    ).fetchall()
                elif has_nb_rows and has_tax:
                    grp_rows = conn.execute(
                        f"""
                        SELECT COALESCE(n.grade_band, 'custom') AS grade_band,
                               COALESCE(n.subject_id, '') AS subject_id,
                               COALESCE(n.module_id, '') AS module_id,
                               MAX(COALESCE(NULLIF(n.material_title, ''), '')) AS sample_title,
                               COUNT(*) AS total_cards,
                               0 AS unresolved_mistakes,
                               0 AS due_count,
                               0 AS overdue_count,
                               0 AS leech_count
                        FROM notebook_entries n
                        LEFT JOIN sessions s ON s.id = n.session_id
                        WHERE (n.session_id IS NULL OR s.deleted_at IS NULL)
                          AND {paper_guard}
                          {acl_sql}
                        GROUP BY COALESCE(n.grade_band, 'custom'), COALESCE(n.subject_id, ''), COALESCE(n.module_id, '')
                        """,  # nosec B608
                        acl_params,
                    ).fetchall()
                else:
                    grp_rows = []

                for row in grp_rows:
                    gb = str(row["grade_band"] or "custom")
                    subj = str(row["subject_id"] or "")
                    mod = str(row["module_id"] or "")
                    card_stats_by_group[(gb, subj, mod)] = {
                        "total_cards": int(row["total_cards"] or 0),
                        "due_count": int(row["due_count"] or 0),
                        "overdue_count": int(row["overdue_count"] or 0),
                        "unresolved_mistakes": int(row["unresolved_mistakes"] or 0),
                        "leech_count": int(row["leech_count"] or 0),
                        "sample_title": str(row["sample_title"] or ""),
                    }
                    if subj not in STEM_SUBJECT_GRADE_BAND and gb == "custom":
                        meta = custom_carriers.setdefault(
                            subj, {"sample_title": str(row["sample_title"] or ""), "modules": set()}
                        )
                        if row["sample_title"] and not meta["sample_title"]:
                            meta["sample_title"] = str(row["sample_title"])
                        if mod:
                            meta["modules"].add(mod)

                # Batch SQL 1b (reviewed cards only): compute FSRS retrievability sums per group
                if has_nb_rows and has_tax and has_prs:
                    r_rows = conn.execute(
                        f"""
                        SELECT COALESCE(n.grade_band, 'custom') AS grade_band,
                               COALESCE(n.subject_id, '') AS subject_id,
                               COALESCE(n.module_id, '') AS module_id,
                               r.interval_days, r.stability, r.difficulty, r.last_review_at, r.review_count
                        FROM notebook_entries n
                        LEFT JOIN sessions s ON s.id = n.session_id
                        JOIN practice_review_state r ON r.entry_id = n.id
                        WHERE (n.session_id IS NULL OR s.deleted_at IS NULL)
                          AND COALESCE(r.suspended, 0) = 0
                          AND r.last_review_at IS NOT NULL
                          AND {paper_guard}
                          {acl_sql}
                        """,  # nosec B608
                        acl_params,
                    ).fetchall()
                    for rr in r_rows:
                        key = (
                            str(rr["grade_band"] or "custom"),
                            str(rr["subject_id"] or ""),
                            str(rr["module_id"] or ""),
                        )
                        r_val = compute_card_retrievability(dict(rr), moment)
                        cur_sum, cur_n = r_stats_by_group.get(key, (0.0, 0))
                        r_stats_by_group[key] = (cur_sum + r_val, cur_n + 1)

                # Batch SQL 2: Read all active KCs from learner_kc_state (zero limit=500 cap!)
                has_cognition = (
                    "learner_kc_state" in tables_present
                    and conn.execute("SELECT 1 FROM learner_kc_state LIMIT 1").fetchone() is not None
                )
                if has_cognition:
                    from deeptutor.services.cognition.identity import scope_keys
                    from deeptutor.services.cognition.store import _weights, retention_and_mastery

                    user, workspace = scope_keys(None, None)
                    cog_rows = conn.execute(
                        """
                        SELECT s.*, k.display_name, k.initial_prior, k.domain_tag, k.canonical_slug
                        FROM learner_kc_state s
                        JOIN cognitive_kcs k ON s.kc_id = k.kc_id
                        WHERE s.user_id = ? AND s.workspace_id = ?
                          AND k.status = 'active' AND k.deleted_at IS NULL
                        """,
                        (user, workspace),
                    ).fetchall()
                    weights: tuple[float, ...] | None = None
                    subject_kc_cf_cache: dict[str, dict[str, Any]] = {}
                    static_subject_kc_cf_cache: dict[str, dict[str, tuple[str, str, str]]] = {}
                    fallback_kc_cf: dict[str, Any] | None = None
                    for krow in cog_rows:
                        kd = dict(krow)
                        kid = str(kd["kc_id"] or "")
                        slug = str(kd.get("canonical_slug") or "")
                        if kid.lower().startswith("paper:") or slug.lower().startswith("paper:"):
                            continue
                        if (
                            int(kd.get("verified_attempts") or 0) <= 0
                            and int(kd.get("card_count") or 0) <= 0
                            and int(kd.get("total_attempts") or 0) <= 0
                        ):
                            continue
                        if weights is None:
                            weights = _fsrs_weights if _fsrs_weights is not None else _weights(conn)
                        _, m_live = retention_and_mastery(kd, moment, weights)
                        dtag = str(kd.get("domain_tag") or "")
                        cand_sid = _infer_subject_id_from_kc(
                            registry, kid, domain_tag=dtag, canonical_slug=slug
                        )
                        if registry is None and not cand_sid and not _is_minted_kc_id(kid):
                            registry = _resolve_atlas_registry()
                            cand_sid = _infer_subject_id_from_kc(
                                registry, kid, domain_tag=dtag, canonical_slug=slug
                            )
                        spec = None
                        static_hit: tuple[str, str, str] | None = None
                        if registry is not None:
                            if not hasattr(registry, "_subject_dirs"):
                                if fallback_kc_cf is None:
                                    fallback_kc_cf = _get_kc_by_id_cf(registry)
                                spec = fallback_kc_cf.get(kid.casefold()) or fallback_kc_cf.get(
                                    slug.casefold()
                                )
                            elif cand_sid:
                                scf = subject_kc_cf_cache.get(cand_sid)
                                if scf is None:
                                    scf = _build_subject_kc_cf_map(registry, cand_sid)
                                    subject_kc_cf_cache[cand_sid] = scf
                                spec = scf.get(kid.casefold()) or scf.get(slug.casefold())
                        elif cand_sid:
                            skmap = static_subject_kc_cf_cache.get(cand_sid)
                            if skmap is None:
                                skmap = _get_static_subject_kc_cf_map(cand_sid)
                                static_subject_kc_cf_cache[cand_sid] = skmap
                            static_hit = skmap.get(kid.casefold()) or skmap.get(slug.casefold())
                        subj_id = ""
                        mod_id = ""
                        if spec is not None:
                            subj_id = spec.subject_id
                            mod_id = spec.module_id
                            kid_canon = spec.atlas_kc_id.casefold()
                        elif static_hit is not None:
                            subj_id, mod_id, canon_id = static_hit
                            kid_canon = canon_id.casefold()
                        else:
                            subj_id = cand_sid
                            if subj_id:
                                for cand_id in (kid, slug):
                                    parts = [p for p in str(cand_id or "").split(".") if p]
                                    if len(parts) >= 2 and parts[0] == subj_id:
                                        mod_id = f"{parts[0]}.{parts[1]}"
                                        break
                            kid_canon = slug.strip().casefold() or kid.casefold()
                        if subj_id and kid_canon:
                            grp_map = kc_mastery_by_group.setdefault((subj_id, mod_id), {})
                            prev_m = grp_map.get(kid_canon)
                            grp_map[kid_canon] = (
                                float(m_live) if prev_m is None else max(prev_m, float(m_live))
                            )

                # Batch SQL 3: Custom carrier display names
                custom_names = (
                    _resolve_custom_carrier_names(conn, custom_carriers)
                    if custom_carriers
                    else {}
                )
            else:
                custom_names = {}
    else:
        custom_names = {}

    # Ensure active custom paths without cards still appear in custom_subjects
    for tid, pname, asubj in all_paths_info:
        if asubj in STEM_SUBJECT_GRADE_BAND:
            continue
        ckey = f"course:{tid}"
        if ckey not in custom_carriers:
            custom_carriers[ckey] = {"sample_title": pname, "modules": set()}
            custom_names[ckey] = pname

    stem_groups: dict[str, list[dict[str, Any]]] = {
        "junior_high": [],
        "high_school": [],
        "university": [],
    }
    total_cards = 0
    total_due = 0
    total_overdue = 0

    summary_fn = (
        getattr(registry, "get_subject_module_summaries", None)
        if registry is not None
        else None
    )
    if callable(summary_fn):
        atlas_summaries: dict[str, dict[str, Any]] = summary_fn()
    elif registry is None:
        atlas_summaries = _get_static_atlas_summaries_fast()
    else:
        atlas_summaries = {}

    for sid in STEM_SUBJECT_IDS:
        gb = STEM_SUBJECT_GRADE_BAND[sid]
        subj_summary = atlas_summaries.get(sid) if atlas_summaries else None
        if subj_summary is not None:
            subj_name = str(subj_summary.get("name_zh") or sid)
            atlas_mods_info = [
                (
                    str(m["module_id"]),
                    str(m.get("name_zh") or m["module_id"]),
                    int(m.get("order") or 0),
                    int(m.get("total_kcs") or 0),
                )
                for m in (subj_summary.get("modules") or [])
            ]
        else:
            subj_spec = _lookup_atlas_subject(registry, sid)
            subj_name = subj_spec.name_zh if subj_spec is not None else sid
            atlas_mods_info = [
                (m.module_id, m.name_zh, m.order, len(m.kc_ids))
                for m in (
                    sorted(subj_spec.modules, key=lambda m: m.order)
                    if subj_spec is not None
                    else []
                )
            ]
        mod_nodes: list[dict[str, Any]] = []
        subj_cards = 0
        subj_due = 0
        subj_overdue = 0
        subj_mistakes = 0
        subj_leeches = 0
        subj_covered_kcs = 0
        subj_total_kcs = 0
        subj_m_sum = 0.0
        subj_r_sum = 0.0
        subj_r_n = 0

        seen_mods: set[str] = set()
        subj_kc_mastery: dict[str, float] = {}
        for mid, m_name, m_order, m_tot in atlas_mods_info:
            seen_mods.add(mid)
            gstat = card_stats_by_group.get((gb, sid, mid), {})
            r_sum, r_n = r_stats_by_group.get((gb, sid, mid), (0.0, 0))
            kmap = kc_mastery_by_group.get((sid, mid), {})
            m_cov = len(kmap)
            m_sum = sum(kmap.values())
            for k_id, m_v in kmap.items():
                prev_sv = subj_kc_mastery.get(k_id)
                subj_kc_mastery[k_id] = m_v if prev_sv is None else max(prev_sv, m_v)
            m_cards = int(gstat.get("total_cards") or 0)
            m_due = int(gstat.get("due_count") or 0)
            m_over = int(gstat.get("overdue_count") or 0)
            m_mis = int(gstat.get("unresolved_mistakes") or 0)
            m_leech = int(gstat.get("leech_count") or 0)
            m_avg_m, m_cov_avg_m = _honest_mastery_pct(m_sum, m_cov, m_tot)
            m_avg_r = int(round((r_sum / r_n) * 100.0)) if r_n > 0 else None
            mod_nodes.append(
                {
                    "module_id": mid,
                    "name": m_name,
                    "order": m_order,
                    "total_kcs": m_tot,
                    "covered_kcs": m_cov,
                    "total_cards": m_cards,
                    "due_count": m_due,
                    "overdue_count": m_over,
                    "avg_mastery_pct": m_avg_m,
                    "covered_avg_mastery_pct": m_cov_avg_m,
                    "avg_retrievability_pct": m_avg_r,
                }
            )
            subj_total_kcs += m_tot
            subj_cards += m_cards
            subj_due += m_due
            subj_overdue += m_over
            subj_mistakes += m_mis
            subj_leeches += m_leech
            subj_r_sum += r_sum
            subj_r_n += r_n

        # Fold any module_id="" (subject-level without module_id) rows into subject totals
        for (c_gb, c_subj, c_mod), gstat in card_stats_by_group.items():
            if c_subj == sid and c_mod not in seen_mods:
                r_sum, r_n = r_stats_by_group.get((c_gb, c_subj, c_mod), (0.0, 0))
                subj_cards += int(gstat.get("total_cards") or 0)
                subj_due += int(gstat.get("due_count") or 0)
                subj_overdue += int(gstat.get("overdue_count") or 0)
                subj_mistakes += int(gstat.get("unresolved_mistakes") or 0)
                subj_leeches += int(gstat.get("leech_count") or 0)
                subj_r_sum += r_sum
                subj_r_n += r_n
        if (sid, "") in kc_mastery_by_group:
            for k_id, m_v in kc_mastery_by_group[(sid, "")].items():
                prev_sv = subj_kc_mastery.get(k_id)
                subj_kc_mastery[k_id] = m_v if prev_sv is None else max(prev_sv, m_v)

        subj_covered_kcs = (
            min(subj_total_kcs, len(subj_kc_mastery))
            if subj_total_kcs > 0
            else len(subj_kc_mastery)
        )
        subj_m_sum = sum(subj_kc_mastery.values())
        s_avg_m, s_cov_avg_m = _honest_mastery_pct(subj_m_sum, subj_covered_kcs, subj_total_kcs)

        linked_pid = stem_linked_path.get(sid, "")
        activated = bool(subj_cards > 0 or subj_covered_kcs > 0 or linked_pid)
        subj_node = {
            "subject_id": sid,
            "grade_band": gb,
            "track": "stem",
            "name": subj_name,
            "activated": activated,
            "linked_path_id": linked_pid,
            "content_workspace_id": content_workspace_id,
            "total_kcs": subj_total_kcs,
            "covered_kcs": subj_covered_kcs,
            "total_cards": subj_cards,
            "due_count": subj_due,
            "overdue_count": subj_overdue,
            "unresolved_mistakes": subj_mistakes,
            "leech_count": subj_leeches,
            "avg_mastery_pct": s_avg_m,
            "covered_avg_mastery_pct": s_cov_avg_m,
            "avg_retrievability_pct": (
                int(round((subj_r_sum / subj_r_n) * 100.0)) if subj_r_n > 0 else None
            ),
            "modules": mod_nodes,
        }
        stem_groups[gb].append(subj_node)
        total_cards += subj_cards
        total_due += subj_due
        total_overdue += subj_overdue

    custom_subjects: list[dict[str, Any]] = []
    uncategorized_count = 0
    for c_subj in sorted(custom_carriers.keys()):
        if c_subj.startswith("course:"):
            track = "course"
            linked_pid = c_subj[7:]
        elif c_subj.startswith("material:"):
            track = "material"
            linked_pid = ""
        else:
            track = "category"
            linked_pid = ""

        c_cards = 0
        c_due = 0
        c_over = 0
        c_mis = 0
        c_leech = 0
        c_r_sum = 0.0
        c_r_n = 0
        c_mods: list[dict[str, Any]] = []
        for (c_gb, grp_subj, grp_mod), gstat in sorted(card_stats_by_group.items()):
            if c_gb != "custom" or grp_subj != c_subj:
                continue
            r_sum, r_n = r_stats_by_group.get((c_gb, grp_subj, grp_mod), (0.0, 0))
            mc = int(gstat.get("total_cards") or 0)
            md = int(gstat.get("due_count") or 0)
            mo = int(gstat.get("overdue_count") or 0)
            mm = int(gstat.get("unresolved_mistakes") or 0)
            ml = int(gstat.get("leech_count") or 0)
            c_cards += mc
            c_due += md
            c_over += mo
            c_mis += mm
            c_leech += ml
            c_r_sum += r_sum
            c_r_n += r_n
            if grp_mod:
                c_mods.append(
                    {
                        "module_id": grp_mod,
                        "name": grp_mod,
                        "order": len(c_mods) + 1,
                        "total_kcs": 0,
                        "covered_kcs": 0,
                        "total_cards": mc,
                        "due_count": md,
                        "overdue_count": mo,
                        "avg_mastery_pct": None,
                        "covered_avg_mastery_pct": None,
                        "avg_retrievability_pct": (
                            int(round((r_sum / r_n) * 100.0)) if r_n > 0 else None
                        ),
                    }
                )
        if c_subj == "":
            uncategorized_count = c_cards
        total_cards += c_cards
        total_due += c_due
        total_overdue += c_over
        if c_cards > 0 or linked_pid:
            custom_subjects.append(
                {
                    "subject_id": c_subj,
                    "grade_band": "custom",
                    "track": track,
                    "name": custom_names.get(c_subj, c_subj or "未归类待整理"),
                    "activated": True,
                    "linked_path_id": linked_pid,
                    "content_workspace_id": content_workspace_id,
                    "total_kcs": 0,
                    "covered_kcs": 0,
                    "total_cards": c_cards,
                    "due_count": c_due,
                    "overdue_count": c_over,
                    "unresolved_mistakes": c_mis,
                    "leech_count": c_leech,
                    "avg_mastery_pct": None,
                    "covered_avg_mastery_pct": None,
                    "avg_retrievability_pct": (
                        int(round((c_r_sum / c_r_n) * 100.0)) if c_r_n > 0 else None
                    ),
                    "modules": c_mods,
                }
            )

    overview = {
        "timezone": timezone,
        "total_cards": total_cards,
        "total_due": total_due,
        "total_overdue": total_overdue,
        "uncategorized_count": uncategorized_count,
        "backfill_pending": backfill_pending,
        "unavailable_workspaces": [],
        "stem_groups": stem_groups,
        "custom_subjects": custom_subjects,
    }
    return overview, kc_mastery_by_group


def get_subjects_overview(
    db_path: Path,
    *,
    timezone: str = "UTC",
    now: float | None = None,
    allowed_material_ids: set[str] | None = None,
    content_workspace_id: str = "",
    run_backfill: bool = True,
) -> dict[str, Any]:
    """3-batch-SQL subjects overview for the hierarchical Review Scope Tree (M8-Review §3.2)."""
    overview, _ = _get_subjects_overview_with_kc_mastery(
        db_path,
        timezone=timezone,
        now=now,
        allowed_material_ids=allowed_material_ids,
        content_workspace_id=content_workspace_id,
        run_backfill=run_backfill,
    )
    return overview


async def get_subjects_overview_multi(
    *,
    timezone: str = "UTC",
    now: float | None = None,
) -> dict[str, Any]:
    """Aggregate `get_subjects_overview` across all active workspaces (M8-Review §3.2)."""
    acc_id, allowed_key, allowed_snapshot = _cache_scope_identity()
    now_bucket = float(now) if now is not None else None
    lock_key = ("overview_multi", acc_id, allowed_key, timezone)
    cache_key = (*lock_key, now_bucket)
    layouts = _resolve_workspace_store_layouts()
    current_sigs = _workspace_db_signatures(layouts)
    now_mono = time.monotonic()
    cached_result = _multi_read_cache_get(cache_key, current_sigs, now_mono)
    if cached_result is not None:
        return cached_result

    async with _get_singleflight_lock(lock_key):
        layouts = _resolve_workspace_store_layouts()
        current_sigs = _workspace_db_signatures(layouts)
        now_mono = time.monotonic()
        cached_result = _multi_read_cache_get(cache_key, current_sigs, now_mono)
        if cached_result is not None:
            return cached_result

        moment = time.time() if now is None else float(now)
        shared_fsrs_weights = _resolve_multi_fsrs_weights(layouts, current_sigs)

        if len(layouts) == 1:
            from deeptutor.services.workspace.context import workspace_context

            ws_id, ws_name, scope, db_path, _ldb_p, learning_dir = layouts[0]
            ctx_target = scope if scope is not None else ws_id
            try:
                with workspace_context(ctx_target):
                    ov, _kc_map = await asyncio.to_thread(
                        _get_subjects_overview_with_kc_mastery,
                        db_path,
                        timezone=timezone,
                        now=moment,
                        allowed_material_ids=allowed_snapshot,
                        content_workspace_id=ws_id,
                        run_backfill=False,
                        learning_dir=learning_dir,
                        _fsrs_weights=shared_fsrs_weights,
                    )
                if (
                    int(ov.get("total_cards") or 0) > 0
                    and os.path.isfile(db_path)
                    and should_schedule_taxonomy_backfill(db_path)
                ):
                    await schedule_background_taxonomy_backfill(db_path, now=moment)
                merged = {
                    **ov,
                    "content_workspace_id": ws_id,
                    "content_workspace_name": ws_name,
                    "unavailable_workspaces": [],
                }
            except Exception:  # noqa: BLE001
                logger.warning(
                    "Workspace navigation index unavailable: %s", ws_id, exc_info=True
                )
                from deeptutor.services.session import get_sqlite_session_store

                fallback_db = Path(get_sqlite_session_store().db_path)
                empty = await asyncio.to_thread(
                    get_subjects_overview,
                    fallback_db,
                    timezone=timezone,
                    now=moment,
                    run_backfill=False,
                )
                empty["unavailable_workspaces"] = [ws_id]
                return empty
            post_sigs = _workspace_db_signatures(layouts)
            _multi_read_cache_set(cache_key, post_sigs, merged)
            return merged

        async def _read_ws(
            ws_id: str, ws_name: str, db_path: Path, learning_dir: Path
        ) -> tuple[dict[str, Any], dict[tuple[str, str], dict[str, float]]]:
            ov, kc_map = await asyncio.to_thread(
                _get_subjects_overview_with_kc_mastery,
                db_path,
                timezone=timezone,
                now=moment,
                allowed_material_ids=allowed_snapshot,
                content_workspace_id=ws_id,
                run_backfill=False,
                learning_dir=learning_dir,
                _fsrs_weights=shared_fsrs_weights,
            )
            if (
                int(ov.get("total_cards") or 0) > 0
                and os.path.isfile(db_path)
                and should_schedule_taxonomy_backfill(db_path)
            ):
                await schedule_background_taxonomy_backfill(db_path, now=moment)
            ov = {
                **ov,
                "content_workspace_id": ws_id,
                "content_workspace_name": ws_name,
            }
            return ov, kc_map

        slot_results, unavailable = await _read_workspace_indexes_concurrent(
            _read_ws, max_concurrency=4, layouts=layouts
        )
        rows = [item[0] for item in slot_results]
        ws_kc_maps = [item[1] for item in slot_results]
        if not rows:
            from deeptutor.services.session import get_sqlite_session_store

            db_path = Path(get_sqlite_session_store().db_path)
            empty = await asyncio.to_thread(
                get_subjects_overview,
                db_path,
                timezone=timezone,
                now=moment,
                run_backfill=False,
            )
            empty["unavailable_workspaces"] = unavailable
            return empty

        if len(rows) == 1:
            merged = dict(rows[0])
            merged["unavailable_workspaces"] = unavailable
            post_sigs = _workspace_db_signatures(layouts)
            _multi_read_cache_set(cache_key, post_sigs, merged)
            return merged

        # Deduplicate per-KC mastery across workspaces so cross-workspace totals never inflate
        merged_kc_map: dict[tuple[str, str], dict[str, float]] = {}
        for kc_map in ws_kc_maps:
            for grp_key, kdict in kc_map.items():
                dst = merged_kc_map.setdefault(grp_key, {})
                for kid_canon, m_val in kdict.items():
                    prev = dst.get(kid_canon)
                    dst[kid_canon] = m_val if prev is None else max(prev, m_val)

        # Merge STEM groups across workspaces by (grade_band, subject_id, module_id)
        merged_stem: dict[str, dict[str, dict[str, Any]]] = {
            "junior_high": {},
            "high_school": {},
            "university": {},
        }
        custom_subjects: list[dict[str, Any]] = []
        total_cards = 0
        total_due = 0
        total_overdue = 0
        uncategorized_count = 0
        backfill_pending = False

        for ws_ov in rows:
            total_cards += int(ws_ov.get("total_cards") or 0)
            total_due += int(ws_ov.get("total_due") or 0)
            total_overdue += int(ws_ov.get("total_overdue") or 0)
            uncategorized_count += int(ws_ov.get("uncategorized_count") or 0)
            backfill_pending = backfill_pending or bool(ws_ov.get("backfill_pending"))
            for gb in ("junior_high", "high_school", "university"):
                for snode in ws_ov.get("stem_groups", {}).get(gb, []):
                    sid = str(snode["subject_id"])
                    slot = merged_stem[gb].get(sid)
                    if slot is None:
                        slot = {
                            **snode,
                            "content_workspace_id": "",
                            "_m_sum_fallback": 0.0,
                            "_r_weighted": 0.0,
                            "_r_weight": 0,
                            "_mods_by_id": {},
                        }
                        for m in snode.get("modules") or []:
                            mid = str(m["module_id"])
                            m_copy = {**m, "_m_sum_fallback": 0.0, "_r_weighted": 0.0, "_r_weight": 0}
                            m_cov_i = int(m.get("covered_kcs") or 0)
                            m_cov_pct = m.get("covered_avg_mastery_pct")
                            if m_cov_pct is None and m.get("avg_mastery_pct") is not None and int(m.get("total_kcs") or 0) > 0 and m_cov_i > 0:
                                m_copy["_m_sum_fallback"] = (float(m["avg_mastery_pct"]) / 100.0) * int(m["total_kcs"])
                            elif m_cov_pct is not None and m_cov_i > 0:
                                m_copy["_m_sum_fallback"] = (float(m_cov_pct) / 100.0) * m_cov_i
                            if m.get("avg_retrievability_pct") is not None and int(m.get("total_cards") or 0) > 0:
                                m_copy["_r_weighted"] = float(m["avg_retrievability_pct"]) * int(m["total_cards"])
                                m_copy["_r_weight"] = int(m["total_cards"])
                            slot["_mods_by_id"][mid] = m_copy
                        s_cov_i = int(snode.get("covered_kcs") or 0)
                        s_cov_pct = snode.get("covered_avg_mastery_pct")
                        if s_cov_pct is None and snode.get("avg_mastery_pct") is not None and int(snode.get("total_kcs") or 0) > 0 and s_cov_i > 0:
                            slot["_m_sum_fallback"] = (float(snode["avg_mastery_pct"]) / 100.0) * int(snode["total_kcs"])
                        elif s_cov_pct is not None and s_cov_i > 0:
                            slot["_m_sum_fallback"] = (float(s_cov_pct) / 100.0) * s_cov_i
                        if snode.get("avg_retrievability_pct") is not None and int(snode.get("total_cards") or 0) > 0:
                            slot["_r_weighted"] = float(snode["avg_retrievability_pct"]) * int(snode["total_cards"])
                            slot["_r_weight"] = int(snode["total_cards"])
                        merged_stem[gb][sid] = slot
                    else:
                        slot["activated"] = bool(slot["activated"] or snode.get("activated"))
                        if not slot["linked_path_id"] and snode.get("linked_path_id"):
                            slot["linked_path_id"] = str(snode["linked_path_id"])
                        slot["covered_kcs"] += int(snode.get("covered_kcs") or 0)
                        slot["total_cards"] += int(snode.get("total_cards") or 0)
                        slot["due_count"] += int(snode.get("due_count") or 0)
                        slot["overdue_count"] += int(snode.get("overdue_count") or 0)
                        slot["unresolved_mistakes"] += int(snode.get("unresolved_mistakes") or 0)
                        slot["leech_count"] += int(snode.get("leech_count") or 0)
                        s_cov_i = int(snode.get("covered_kcs") or 0)
                        s_cov_pct = snode.get("covered_avg_mastery_pct")
                        if s_cov_pct is None and snode.get("avg_mastery_pct") is not None and int(snode.get("total_kcs") or 0) > 0 and s_cov_i > 0:
                            slot["_m_sum_fallback"] += (float(snode["avg_mastery_pct"]) / 100.0) * int(snode["total_kcs"])
                        elif s_cov_pct is not None and s_cov_i > 0:
                            slot["_m_sum_fallback"] += (float(s_cov_pct) / 100.0) * s_cov_i
                        if snode.get("avg_retrievability_pct") is not None and int(snode.get("total_cards") or 0) > 0:
                            slot["_r_weighted"] += float(snode["avg_retrievability_pct"]) * int(snode["total_cards"])
                            slot["_r_weight"] += int(snode["total_cards"])
                        for m in snode.get("modules") or []:
                            mid = str(m["module_id"])
                            ms = slot["_mods_by_id"].get(mid)
                            if ms is None:
                                ms = {**m, "_m_sum_fallback": 0.0, "_r_weighted": 0.0, "_r_weight": 0}
                                slot["_mods_by_id"][mid] = ms
                            else:
                                ms["covered_kcs"] += int(m.get("covered_kcs") or 0)
                                ms["total_cards"] += int(m.get("total_cards") or 0)
                                ms["due_count"] += int(m.get("due_count") or 0)
                                ms["overdue_count"] += int(m.get("overdue_count") or 0)
                            m_cov_i = int(m.get("covered_kcs") or 0)
                            m_cov_pct = m.get("covered_avg_mastery_pct")
                            if m_cov_pct is None and m.get("avg_mastery_pct") is not None and int(m.get("total_kcs") or 0) > 0 and m_cov_i > 0:
                                ms["_m_sum_fallback"] += (float(m["avg_mastery_pct"]) / 100.0) * int(m["total_kcs"])
                            elif m_cov_pct is not None and m_cov_i > 0:
                                ms["_m_sum_fallback"] += (float(m_cov_pct) / 100.0) * m_cov_i
                            if m.get("avg_retrievability_pct") is not None and int(m.get("total_cards") or 0) > 0:
                                ms["_r_weighted"] += float(m["avg_retrievability_pct"]) * int(m["total_cards"])
                                ms["_r_weight"] += int(m["total_cards"])
            custom_subjects.extend(ws_ov.get("custom_subjects") or [])

        final_stem: dict[str, list[dict[str, Any]]] = {"junior_high": [], "high_school": [], "university": []}
        has_kc_maps = bool(ws_kc_maps)
        for gb in ("junior_high", "high_school", "university"):
            for slot in merged_stem[gb].values():
                sid = str(slot["subject_id"])
                s_m_fallback = slot.pop("_m_sum_fallback")
                rw = slot.pop("_r_weighted")
                rwt = slot.pop("_r_weight")
                mods_map = slot.pop("_mods_by_id")

                subj_kc_merged: dict[str, float] = {}
                if has_kc_maps:
                    for (g_sid, _), kdict in merged_kc_map.items():
                        if g_sid == sid:
                            for kid_c, mv in kdict.items():
                                prev_mv = subj_kc_merged.get(kid_c)
                                subj_kc_merged[kid_c] = mv if prev_mv is None else max(prev_mv, mv)
                    s_tot = int(slot.get("total_kcs") or 0)
                    s_cov = min(s_tot, len(subj_kc_merged)) if s_tot > 0 else len(subj_kc_merged)
                    s_m_sum = sum(subj_kc_merged.values())
                else:
                    s_tot = int(slot.get("total_kcs") or 0)
                    s_cov = min(s_tot, int(slot.get("covered_kcs") or 0)) if s_tot > 0 else int(slot.get("covered_kcs") or 0)
                    s_m_sum = s_m_fallback

                slot["covered_kcs"] = s_cov
                slot["avg_mastery_pct"], slot["covered_avg_mastery_pct"] = _honest_mastery_pct(
                    s_m_sum, s_cov, s_tot
                )
                slot["avg_retrievability_pct"] = int(round(rw / rwt)) if rwt > 0 else None

                final_mods: list[dict[str, Any]] = []
                for ms in sorted(mods_map.values(), key=lambda x: int(x.get("order") or 0)):
                    mid = str(ms["module_id"])
                    mm_fallback = ms.pop("_m_sum_fallback")
                    mrw = ms.pop("_r_weighted")
                    mrwt = ms.pop("_r_weight")
                    m_tot = int(ms.get("total_kcs") or 0)
                    if has_kc_maps:
                        m_kdict = merged_kc_map.get((sid, mid), {})
                        m_cov = min(m_tot, len(m_kdict)) if m_tot > 0 else len(m_kdict)
                        m_sum = sum(m_kdict.values())
                    else:
                        m_cov = min(m_tot, int(ms.get("covered_kcs") or 0)) if m_tot > 0 else int(ms.get("covered_kcs") or 0)
                        m_sum = mm_fallback
                    ms["covered_kcs"] = m_cov
                    ms["avg_mastery_pct"], ms["covered_avg_mastery_pct"] = _honest_mastery_pct(
                        m_sum, m_cov, m_tot
                    )
                    ms["avg_retrievability_pct"] = int(round(mrw / mrwt)) if mrwt > 0 else None
                    final_mods.append(ms)
                slot["modules"] = final_mods
                final_stem[gb].append(slot)

        result = {
            "timezone": timezone,
            "total_cards": total_cards,
            "total_due": total_due,
            "total_overdue": total_overdue,
            "uncategorized_count": uncategorized_count,
            "backfill_pending": backfill_pending,
            "unavailable_workspaces": unavailable,
            "stem_groups": final_stem,
            "custom_subjects": custom_subjects,
        }
        post_sigs = _workspace_db_signatures(layouts)
        _multi_read_cache_set(cache_key, post_sigs, result)
        return result


def get_subject_diagnosis(
    db_path: Path,
    *,
    subject_id: str,
    module_id: str = "",
    days: int = 30,
    language: str = "zh",
    timezone: str = "UTC",
    now: float | None = None,
    allowed_material_ids: set[str] | None = None,
    content_workspace_id: str = "",
    learning_dir: Path | None = None,
) -> dict[str, Any]:
    """5-batch-SQL Per-Subject & Module Weak-Point Diagnosis + Cross-Grade Prereq Root Causes (M8-Review §3.3 & Patch #21)."""
    from deeptutor.multi_user.learning_access import (
        assigned_reading_material_ids,
        is_learning_path_allowed,
        notebook_entry_acl_sql,
    )

    from .storage import PracticeStore

    clean_subj = str(subject_id or "").strip()
    clean_mod = str(module_id or "").strip()
    eff_days = 7 if int(days or 30) <= 7 else 30
    moment = time.time() if now is None else float(now)
    zone = _resolve_zone(timezone)
    end_local_date = datetime.fromtimestamp(moment, zone).date()
    start_local_date = end_local_date - timedelta(days=eff_days - 1)
    since_ts = datetime.combine(start_local_date, dt_time.min, zone).timestamp()
    trend_buckets: dict[str, dict[str, Any]] = {}
    for offset_d in range(eff_days):
        d_key = (start_local_date + timedelta(days=offset_d)).isoformat()
        trend_buckets[d_key] = {
            "date": d_key,
            "attempts": 0,
            "graded": 0,
            "correct": 0,
            "accuracy_pct": None,
        }
    allowed = (
        allowed_material_ids
        if allowed_material_ids is not None
        else assigned_reading_material_ids()
    )

    registry = _resolve_atlas_registry()
    is_stem = clean_subj in STEM_SUBJECT_GRADE_BAND
    subj_spec = _lookup_atlas_subject(registry, clean_subj) if is_stem else None
    grade_band = STEM_SUBJECT_GRADE_BAND.get(clean_subj, "custom")

    # Map learning paths to subjects for recommended detour resolution & cognitive scoping
    path_by_subj: dict[str, str] = {}
    path_by_kc: dict[str, str] = {}
    subject_path_ids: set[str] = set()
    try:
        lstore = _open_learning_store_if_present(learning_dir)
        if lstore is not None:
            for tid in lstore.list_all():
                if not tid or not lstore.exists(tid):
                    continue
                if not is_learning_path_allowed(tid, allowed, lstore=lstore):
                    continue
                prog = lstore.load(tid)
                if prog is None:
                    continue
                asubj = str(getattr(prog, "atlas_subject_id", "") or "").strip()
                if asubj and asubj not in path_by_subj:
                    path_by_subj[asubj] = tid
                if asubj == clean_subj or clean_subj == f"course:{tid}":
                    subject_path_ids.add(tid)
                for m in prog.modules:
                    for kp in m.knowledge_points:
                        akc = str(getattr(kp, "atlas_kc_id", "") or "").strip()
                        if akc and akc.casefold() not in path_by_kc:
                            path_by_kc[akc.casefold()] = tid
                        path_by_kc.setdefault(kp.id.casefold(), tid)
    except Exception:  # noqa: BLE001
        pass

    scope_obj = PracticeScopeFilter(
        grade_band="custom" if not is_stem else "",
        subject_id="" if clean_subj in {"uncategorized", "__uncategorized__"} else clean_subj,
        module_id=clean_mod,
    )
    is_uncat = clean_subj in {"", "uncategorized", "__uncategorized__"}

    cards_by_kc: dict[str, dict[str, Any]] = {}
    all_kc_rows: dict[str, dict[str, Any]] = {}
    module_ev_counts: dict[str, dict[str, int]] = {}
    indep_graded = 0
    indep_correct = 0
    total_due = 0
    unresolved_mistakes = 0
    leech_count = 0
    subj_r_sum = 0.0
    subj_r_n = 0
    mc_agg: dict[str, dict[str, Any]] = {}
    assisted_by_kc: dict[str, int] = {}
    cbm_by_kc: dict[str, dict[str, Any]] = {}
    cog_first_ver_by_kc: dict[str, float] = {}
    graph_prereq_edges: dict[str, list[str]] = {}
    kc_alias_to_canonical: dict[str, str] = {}
    kc_display_names: dict[str, str] = {}
    custom_title = ""

    subj_kc_cf = _build_subject_kc_cf_map(registry, clean_subj) if is_stem else {}

    def _resolve_kc_id(raw_val: str) -> str:
        clean_val = str(raw_val or "").strip()
        if not clean_val:
            return clean_val
        mapped = kc_alias_to_canonical.get(clean_val.casefold())
        if mapped:
            return mapped
        if registry is not None:
            aspec = _lookup_atlas_kc_lazy(
                registry, clean_val, target_subject_id=clean_subj, local_cf=subj_kc_cf
            )
            if aspec is not None:
                return aspec.atlas_kc_id
        return clean_val

    kc_to_mod: dict[str, str] = {}
    if is_stem and subj_spec is not None:
        for mod_s in subj_spec.modules:
            if clean_mod and mod_s.module_id != clean_mod:
                continue
            for raw_kid in mod_s.kc_ids:
                kc_to_mod[raw_kid.casefold()] = mod_s.module_id

    if db_path.exists():
        with open_sqlite(db_path, timeout=8) as conn:
            conn.row_factory = sqlite3.Row
            alias_map, name_map = _load_kc_resolution_maps(
                conn, registry, target_subject_id=clean_subj if is_stem else ""
            )
            kc_alias_to_canonical.update(alias_map)
            kc_display_names.update(name_map)
            has_nb = bool(
                conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
                ).fetchone()
            )
            if has_nb:
                _initialize_practice_cached(conn, db_path)
                acl_sql, acl_params = notebook_entry_acl_sql(allowed, alias="n")
                paper_guard = exclude_paper_fsrs_entry_sql(conn, alias="n")
                nb_cols = {
                    str(r[1])
                    for r in conn.execute("PRAGMA table_info(notebook_entries)").fetchall()
                }
                has_tax = {"grade_band", "subject_id", "module_id"} <= nb_cols
                if is_uncat and has_tax:
                    scope_sql = " AND COALESCE(n.grade_band, 'custom') = 'custom' AND COALESCE(n.subject_id, '') = ''"
                    scope_params: list[Any] = []
                else:
                    scope_sql, scope_params = build_taxonomy_scope_sql(
                        conn, scope_obj, alias="n"
                    )

                base_where = (
                    f"(n.session_id IS NULL OR s.deleted_at IS NULL) "
                    f"AND {paper_guard} {scope_sql} {acl_sql}"
                )
                base_params = [*scope_params, *acl_params]

                # SQL 1: Active cards in subject/module scope
                card_rows = conn.execute(
                    f"""
                    SELECT n.id, n.knowledge_point_id, n.section_title, n.material_title,
                           {"COALESCE(n.module_id, '') AS module_id," if has_tax else "'' AS module_id,"}
                           n.resolved,
                           CASE WHEN {_IS_UNSEEN_BANK_SQL} THEN 1 ELSE 0 END AS is_unseen,
                           {_DUE_AT_SQL} AS effective_due,
                           r.interval_days, r.stability, r.difficulty, r.last_review_at,
                           COALESCE(r.is_mistake, 0) AS is_mistake,
                           COALESCE(r.lapses, 0) AS lapses,
                           COALESCE(r.review_count, 0) AS review_count,
                           COALESCE(r.consecutive_implicit_count, 0) AS consecutive_implicit_count,
                           r.effective_anchor_at
                    FROM notebook_entries n
                    LEFT JOIN sessions s ON s.id = n.session_id
                    LEFT JOIN practice_review_state r ON r.entry_id = n.id
                    WHERE {base_where}
                      AND COALESCE(r.suspended, 0) = 0
                    """,  # nosec B608
                    base_params,
                ).fetchall()

                entry_ids_in_scope: list[int] = []
                kc_ids_in_scope: set[str] = set()
                for crow in card_rows:
                    cd = dict(crow)
                    entry_ids_in_scope.append(int(cd["id"]))
                    if not custom_title and cd.get("material_title"):
                        custom_title = str(cd["material_title"])
                    kid_raw = (
                        str(cd.get("knowledge_point_id") or "").strip()
                        or str(cd.get("section_title") or "").strip()
                        or "__untagged__"
                    )
                    kid = _resolve_kc_id(kid_raw)
                    kc_ids_in_scope.add(kid_raw)
                    kc_ids_in_scope.add(kid)
                    sec_t = str(cd.get("section_title") or "").strip()
                    if sec_t and not _is_minted_kc_id(sec_t):
                        kc_display_names.setdefault(kid.casefold(), sec_t)
                    mod_val = str(cd.get("module_id") or "")
                    is_due = not bool(cd["is_unseen"]) and float(cd["effective_due"] or 0.0) <= moment
                    is_mis = int(cd["is_mistake"] or 0) == 1 and int(cd.get("resolved") or 0) == 0
                    is_leech = int(cd["lapses"] or 0) >= 4
                    if is_due:
                        total_due += 1
                    if is_mis:
                        unresolved_mistakes += 1
                    if is_leech:
                        leech_count += 1
                    r_val: float | None = None
                    if cd.get("last_review_at") is not None:
                        r_val = compute_card_retrievability(cd, moment)
                        subj_r_sum += r_val
                        subj_r_n += 1

                    slot = cards_by_kc.setdefault(
                        kid,
                        {
                            "kc_id": kid,
                            "module_id": mod_val,
                            "card_count": 0,
                            "due_count": 0,
                            "unresolved_mistakes": 0,
                            "r_sum": 0.0,
                            "r_n": 0,
                            "max_stability": 0.0,
                            "max_last_review_at": None,
                            "max_lapses": 0,
                            "fire_implicit_credited": False,
                            "fire_last_credited_at": None,
                            "fire_consecutive_implicit": 0,
                        },
                    )
                    slot["card_count"] += 1
                    try:
                        cand_stab = float(cd.get("stability") or cd.get("interval_days") or 0.0)
                    except (TypeError, ValueError):
                        cand_stab = 0.0
                    slot["max_stability"] = max(float(slot["max_stability"]), cand_stab)
                    slot["max_lapses"] = max(int(slot["max_lapses"]), int(cd.get("lapses") or 0))
                    if cd.get("last_review_at") is not None:
                        lrev = float(cd["last_review_at"])
                        prev_lrev = slot["max_last_review_at"]
                        slot["max_last_review_at"] = lrev if prev_lrev is None else max(float(prev_lrev), lrev)
                    kc_to_mod.setdefault(kid.casefold(), mod_val)
                    kc_to_mod.setdefault(kid_raw.casefold(), mod_val)
                    if is_due:
                        slot["due_count"] += 1
                    if is_mis:
                        slot["unresolved_mistakes"] += 1
                    if r_val is not None:
                        slot["r_sum"] += r_val
                        slot["r_n"] += 1
                    imp_cnt = int(cd.get("consecutive_implicit_count") or 0)
                    if imp_cnt > 0:
                        slot["fire_implicit_credited"] = True
                        slot["fire_consecutive_implicit"] = max(
                            slot["fire_consecutive_implicit"], imp_cnt
                        )
                        ea = cd.get("effective_anchor_at")
                        if ea is not None:
                            prev_ea = slot["fire_last_credited_at"]
                            slot["fire_last_credited_at"] = (
                                float(ea) if prev_ea is None else max(float(prev_ea), float(ea))
                            )

                # SQL 2: Read all learner_kc_state in workspace (also needed for prereq mastery checks!)
                has_cog = bool(
                    conn.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='learner_kc_state'"
                    ).fetchone()
                )
                if has_cog:
                    from deeptutor.services.cognition.identity import scope_keys
                    from deeptutor.services.cognition.store import _weights, retention_and_mastery

                    user, workspace = scope_keys(None, None)
                    weights = _weights(conn)
                    for krow in conn.execute(
                        """
                        SELECT s.*, k.display_name, k.initial_prior, k.domain_tag, k.canonical_slug
                        FROM learner_kc_state s
                        JOIN cognitive_kcs k ON s.kc_id = k.kc_id
                        WHERE s.user_id = ? AND s.workspace_id = ?
                          AND k.status = 'active' AND k.deleted_at IS NULL
                        """,
                        (user, workspace),
                    ).fetchall():
                        kd = dict(krow)
                        kid = str(kd["kc_id"] or "")
                        if kid.lower().startswith("paper:"):
                            continue
                        _, m_live = retention_and_mastery(kd, moment, weights)
                        row_payload = {
                            **kd,
                            "m_live": round(float(m_live), 4),
                        }
                        all_kc_rows[kid] = row_payload
                        all_kc_rows[kid.casefold()] = row_payload
                        resolved_kid = _resolve_kc_id(kid)
                        if resolved_kid and resolved_kid.casefold() != kid.casefold():
                            prev_r = all_kc_rows.get(resolved_kid.casefold())
                            if prev_r is None or int(kd.get("total_attempts") or 0) > int(
                                prev_r.get("total_attempts") or 0
                            ):
                                all_kc_rows[resolved_kid] = row_payload
                                all_kc_rows[resolved_kid.casefold()] = row_payload

                    # Also load kc_graph_edges (prerequisite_of) for fallback prereq lookup
                    for erow in conn.execute(
                        """
                        SELECT src_kc_id, dst_kc_id FROM kc_graph_edges
                        WHERE user_id = ? AND workspace_id = ?
                          AND edge_type = 'prerequisite_of' AND deleted_at IS NULL
                        """,
                        (user, workspace),
                    ).fetchall():
                        src, dst = str(erow[0] or ""), str(erow[1] or "")
                        if src and dst:
                            graph_prereq_edges.setdefault(dst, []).append(src)

                # SQL 3: UNION/dedup 4-state evidence breakdown & independent accuracy across
                # `practice_review_events` AND `cognitive_evidence_log` (placement / mastery_path).
                ev_cols = {
                    str(r[1])
                    for r in conn.execute("PRAGMA table_info(practice_review_events)").fetchall()
                }
                cram_clause = "AND COALESCE(e.is_cram, 0) = 0" if "is_cram" in ev_cols else ""
                mod_expr = "COALESCE(n.module_id, '')" if has_tax else "''"
                has_cel = bool(
                    conn.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='cognitive_evidence_log'"
                    ).fetchone()
                )
                target_kc_cf_set: set[str] = set(kc_to_mod.keys()) | {
                    k.casefold() for k in kc_ids_in_scope
                }
                cel_scope_parts: list[str] = []
                cel_scope_params: list[Any] = []
                if target_kc_cf_set:
                    kc_list = sorted(target_kc_cf_set)
                    ph_kc = ",".join("?" for _ in kc_list)
                    cel_scope_parts.append(f"lower(cel.kc_id) IN ({ph_kc})")
                    cel_scope_params.extend(kc_list)
                if entry_ids_in_scope:
                    eid_list = sorted(set(entry_ids_in_scope))
                    ph_eid = ",".join("?" for _ in eid_list)
                    cel_scope_parts.append(f"cel.entry_id IN ({ph_eid})")
                    cel_scope_params.extend(eid_list)
                if subject_path_ids and not clean_mod:
                    pid_list = sorted(subject_path_ids)
                    ph_pid = ",".join("?" for _ in pid_list)
                    cel_scope_parts.append(f"cel.path_id IN ({ph_pid})")
                    cel_scope_params.extend(pid_list)

                cel_dedup_sql = (
                    "NOT EXISTS ("
                    "SELECT 1 FROM practice_review_events pre "
                    "WHERE pre.undone_at IS NULL "
                    "AND ("
                    "(cel.source_ref_id != '' AND (pre.request_id = cel.source_ref_id OR pre.request_id = ('assess:' || cel.source_ref_id))) "
                    "OR (cel.entry_id IS NOT NULL AND pre.entry_id = cel.entry_id AND ABS(pre.reviewed_at - cel.observed_at) <= 1.0)"
                    ")"
                    ")"
                )

                if has_cel and cel_scope_parts:
                    from deeptutor.services.cognition.identity import scope_keys

                    c_user, c_ws = scope_keys(None, None)
                    cel_scope_clause = "(" + " OR ".join(cel_scope_parts) + ")"
                    latest_rows = conn.execute(
                        f"""
                        WITH union_ev AS (
                            SELECT ('e:' || CAST(e.entry_id AS TEXT)) AS dedup_key,
                                   {mod_expr} AS module_id,
                                   n.knowledge_point_id AS kc_id,
                                   n.question_type AS question_type,
                                   COALESCE(e.hint_level_used, 0) AS hint_level,
                                   COALESCE(e.answer_revealed, 0) AS answer_revealed,
                                   e.outcome_json AS outcome_json,
                                   NULL AS cel_correct,
                                   '' AS cel_grading_tier,
                                   '' AS cel_event_kind,
                                   e.reviewed_at AS ts,
                                   0 AS is_cel,
                                   e.rowid AS ord_id
                            FROM practice_review_events e
                            JOIN notebook_entries n ON n.id = e.entry_id
                            LEFT JOIN sessions s ON s.id = n.session_id
                            WHERE {base_where}
                              AND e.undone_at IS NULL
                              {cram_clause}
                            UNION ALL
                            SELECT CASE
                                       WHEN cel.entry_id IS NOT NULL THEN ('e:' || CAST(cel.entry_id AS TEXT))
                                       ELSE ('kc:' || lower(cel.kc_id))
                                   END AS dedup_key,
                                   '' AS module_id,
                                   cel.kc_id AS kc_id,
                                   CASE WHEN cel.is_generative = 1 THEN 'short' ELSE 'choice' END AS question_type,
                                   COALESCE(cel.hint_level, 0) AS hint_level,
                                   COALESCE(cel.answer_revealed, 0) AS answer_revealed,
                                   '' AS outcome_json,
                                   cel.is_correct AS cel_correct,
                                   COALESCE(cel.grading_tier, '') AS cel_grading_tier,
                                   COALESCE(cel.event_kind, '') AS cel_event_kind,
                                   cel.observed_at AS ts,
                                   1 AS is_cel,
                                   cel.sync_seq AS ord_id
                            FROM cognitive_evidence_log cel
                            WHERE cel.user_id = ? AND cel.workspace_id = ?
                              AND cel.voided_at IS NULL
                              AND cel.event_kind NOT IN ('undo_reversal', 'fire_credit', 'learner_override')
                              AND cel.grading_tier != 'self_report'
                              AND lower(cel.kc_id) NOT LIKE 'paper:%'
                              AND {cel_scope_clause}
                              AND {cel_dedup_sql}
                        ),
                        ranked_ev AS (
                            SELECT *,
                                   ROW_NUMBER() OVER (
                                       PARTITION BY dedup_key
                                       ORDER BY ts DESC, is_cel ASC, ord_id DESC
                                   ) AS rn
                            FROM union_ev
                        )
                        SELECT module_id, kc_id, question_type, hint_level, answer_revealed,
                               outcome_json, cel_correct, cel_grading_tier, cel_event_kind, is_cel
                        FROM ranked_ev
                        WHERE rn = 1
                        """,  # nosec B608
                        [*base_params, c_user, c_ws, *cel_scope_params],
                    ).fetchall()
                else:
                    latest_rows = conn.execute(
                        f"""
                        WITH latest_ev AS (
                            SELECT e.entry_id, e.hint_level_used, e.answer_revealed, e.outcome_json,
                                   ROW_NUMBER() OVER (PARTITION BY e.entry_id ORDER BY e.rowid DESC) AS rn
                            FROM practice_review_events e
                            JOIN notebook_entries n ON n.id = e.entry_id
                            LEFT JOIN sessions s ON s.id = n.session_id
                            WHERE {base_where}
                              AND e.undone_at IS NULL
                              {cram_clause}
                        )
                        SELECT {mod_expr} AS module_id, n.knowledge_point_id AS kc_id, n.question_type,
                               le.hint_level_used AS hint_level, le.answer_revealed AS answer_revealed,
                               le.outcome_json, NULL AS cel_correct, '' AS cel_grading_tier,
                               '' AS cel_event_kind, 0 AS is_cel
                        FROM notebook_entries n
                        JOIN latest_ev le ON le.entry_id = n.id AND le.rn = 1
                        """,  # nosec B608
                        base_params,
                    ).fetchall()

                for lrow in latest_rows:
                    mod_key = str(lrow["module_id"] or "")
                    if not mod_key and lrow["kc_id"]:
                        mod_key = kc_to_mod.get(str(lrow["kc_id"]).casefold(), "")
                    counts = module_ev_counts.setdefault(
                        mod_key,
                        {"independent": 0, "pending": 0, "hinted": 0, "revealed": 0, "unmastered": 0},
                    )
                    if int(lrow["is_cel"] or 0) == 1:
                        rev_i = int(lrow["answer_revealed"] or 0)
                        hint_i = int(lrow["hint_level"] or 0)
                        corr_v = lrow["cel_correct"]
                        gtier = str(lrow["cel_grading_tier"] or "")
                        ekind = str(lrow["cel_event_kind"] or "")
                        if rev_i > 0:
                            st_name = "revealed"
                        elif hint_i > 0:
                            st_name = "hinted"
                        elif corr_v == 1 and (gtier == "llm_unconfirmed" or ekind == "qualitative_rubric"):
                            st_name = "pending"
                        elif corr_v == 1:
                            st_name = "independent"
                        else:
                            st_name = "unmastered"
                    else:
                        out = _safe_json_loads(lrow["outcome_json"], {})
                        ev_dict = {
                            "outcome": out,
                            "hint_level_used": int(lrow["hint_level"] or 0),
                            "answer_revealed": int(lrow["answer_revealed"] or 0),
                        }
                        st_name = PracticeStore._derive_state(ev_dict, str(lrow["question_type"] or ""))
                    if st_name in counts:
                        counts[st_name] += 1

                # Independent accuracy & day-bucketed trend in [since_ts, moment] across both tables (deduped)
                if has_cel and cel_scope_parts:
                    from deeptutor.services.cognition.identity import scope_keys

                    c_user, c_ws = scope_keys(None, None)
                    cel_scope_clause = "(" + " OR ".join(cel_scope_parts) + ")"
                    trend_rows = conn.execute(
                        f"""
                        SELECT e.reviewed_at AS ts,
                               CASE
                                   WHEN e.answer_revealed = 0
                                    AND COALESCE(e.hint_level_used, 0) = 0
                                    AND COALESCE(json_extract(e.outcome_json, '$.self_report'), 0) = 0
                                    AND json_extract(e.outcome_json, '$.correct') IN (0, 1)
                                   THEN 1 ELSE 0
                               END AS is_indep_graded,
                               CASE
                                   WHEN e.answer_revealed = 0
                                    AND COALESCE(e.hint_level_used, 0) = 0
                                    AND COALESCE(json_extract(e.outcome_json, '$.self_report'), 0) = 0
                                    AND json_extract(e.outcome_json, '$.correct') = 1
                                   THEN 1 ELSE 0
                               END AS is_hit
                        FROM practice_review_events e
                        JOIN notebook_entries n ON n.id = e.entry_id
                        LEFT JOIN sessions s ON s.id = n.session_id
                        WHERE {base_where}
                          AND e.undone_at IS NULL
                          {cram_clause}
                          AND e.reviewed_at >= ? AND e.reviewed_at <= ?
                        UNION ALL
                        SELECT cel.observed_at AS ts,
                               CASE
                                   WHEN COALESCE(cel.answer_revealed, 0) = 0
                                    AND COALESCE(cel.hint_level, 0) = 0
                                    AND cel.is_correct IN (0, 1)
                                   THEN 1 ELSE 0
                               END AS is_indep_graded,
                               CASE
                                   WHEN COALESCE(cel.answer_revealed, 0) = 0
                                    AND COALESCE(cel.hint_level, 0) = 0
                                    AND cel.is_correct = 1
                                   THEN 1 ELSE 0
                               END AS is_hit
                        FROM cognitive_evidence_log cel
                        WHERE cel.user_id = ? AND cel.workspace_id = ?
                          AND cel.voided_at IS NULL
                          AND cel.event_kind NOT IN ('undo_reversal', 'fire_credit', 'learner_override')
                          AND cel.grading_tier != 'self_report'
                          AND cel.evidence_weight > 0
                          AND cel.observed_at >= ? AND cel.observed_at <= ?
                          AND lower(cel.kc_id) NOT LIKE 'paper:%'
                          AND {cel_scope_clause}
                          AND {cel_dedup_sql}
                        """,  # nosec B608
                        [*base_params, since_ts, moment, c_user, c_ws, since_ts, moment, *cel_scope_params],
                    ).fetchall()
                else:
                    trend_rows = conn.execute(
                        f"""
                        SELECT e.reviewed_at AS ts,
                               CASE
                                   WHEN e.answer_revealed = 0
                                    AND COALESCE(e.hint_level_used, 0) = 0
                                    AND COALESCE(json_extract(e.outcome_json, '$.self_report'), 0) = 0
                                    AND json_extract(e.outcome_json, '$.correct') IN (0, 1)
                                   THEN 1 ELSE 0
                               END AS is_indep_graded,
                               CASE
                                   WHEN e.answer_revealed = 0
                                    AND COALESCE(e.hint_level_used, 0) = 0
                                    AND COALESCE(json_extract(e.outcome_json, '$.self_report'), 0) = 0
                                    AND json_extract(e.outcome_json, '$.correct') = 1
                                   THEN 1 ELSE 0
                               END AS is_hit
                        FROM practice_review_events e
                        JOIN notebook_entries n ON n.id = e.entry_id
                        LEFT JOIN sessions s ON s.id = n.session_id
                        WHERE {base_where}
                          AND e.undone_at IS NULL
                          {cram_clause}
                          AND e.reviewed_at >= ? AND e.reviewed_at <= ?
                        """,  # nosec B608
                        [*base_params, since_ts, moment],
                    ).fetchall()
                for trow in trend_rows:
                    ev_date = datetime.fromtimestamp(float(trow["ts"] or 0.0), zone).date().isoformat()
                    bucket = trend_buckets.get(ev_date)
                    if bucket is None:
                        continue
                    bucket["attempts"] += 1
                    if int(trow["is_indep_graded"] or 0) == 1:
                        bucket["graded"] += 1
                        indep_graded += 1
                        if int(trow["is_hit"] or 0) == 1:
                            bucket["correct"] += 1
                            indep_correct += 1

                # Per-KC assisted counts & CBM hypercorrection stats (deduped across both tables)
                for pre_cbm in conn.execute(
                    f"""
                    SELECT e.entry_id, e.reviewed_at, e.hint_level_used, e.answer_revealed, e.outcome_json,
                           n.knowledge_point_id, n.section_title
                    FROM practice_review_events e
                    JOIN notebook_entries n ON n.id = e.entry_id
                    LEFT JOIN sessions s ON s.id = n.session_id
                    WHERE {base_where}
                      AND e.undone_at IS NULL
                      {cram_clause}
                    """,  # nosec B608
                    base_params,
                ).fetchall():
                    kid_raw = (
                        str(pre_cbm["knowledge_point_id"] or "").strip()
                        or str(pre_cbm["section_title"] or "").strip()
                        or "__untagged__"
                    )
                    kid_resolved = _resolve_kc_id(kid_raw)
                    kid_cf = kid_resolved.casefold()
                    sec_t = str(pre_cbm["section_title"] or "").strip()
                    if sec_t and not _is_minted_kc_id(sec_t):
                        kc_display_names.setdefault(kid_cf, sec_t)
                    if int(pre_cbm["hint_level_used"] or 0) > 0:
                        assisted_by_kc[kid_cf] = assisted_by_kc.get(kid_cf, 0) + 1
                    if int(pre_cbm["answer_revealed"] or 0) != 0:
                        continue
                    out = _safe_json_loads(pre_cbm["outcome_json"], {})
                    if bool(out.get("self_report")) or out.get("correct") not in (True, False):
                        continue
                    conf_s = str(out.get("confidence") or "").strip().lower()
                    raw_prob = out.get("confidence_prob")
                    try:
                        prob = float(raw_prob) if raw_prob is not None else {"certain": 0.95, "unsure": 0.70, "guess": 0.35}.get(conf_s)
                    except (TypeError, ValueError):
                        prob = None
                    quad = str(out.get("cbm_quadrant") or "")
                    if prob is None and quad == "hypercorrection_trap":
                        prob = 0.95
                    if prob is not None:
                        actual = 1.0 if out.get("correct") is True else 0.0
                        slot_cbm = cbm_by_kc.setdefault(
                            kid_cf,
                            {
                                "kc_id": kid_resolved,
                                "brier_sum": 0.0,
                                "cbm_n": 0,
                                "trap_count": 0,
                                "last_trap_at": 0.0,
                                "sample_entry_id": None,
                            },
                        )
                        slot_cbm["brier_sum"] += (prob - actual) ** 2
                        slot_cbm["cbm_n"] += 1
                        is_trap = (
                            quad == "hypercorrection_trap"
                            or (conf_s == "certain" and actual == 0.0)
                            or (actual == 0.0 and prob >= 0.70)
                        )
                        if is_trap:
                            slot_cbm["trap_count"] += 1
                            ts_ev = float(pre_cbm["reviewed_at"] or 0.0)
                            if ts_ev >= float(slot_cbm["last_trap_at"]):
                                slot_cbm["last_trap_at"] = ts_ev
                                slot_cbm["sample_entry_id"] = int(pre_cbm["entry_id"])

                if has_cel and cel_scope_parts:
                    from deeptutor.services.cognition.identity import scope_keys

                    c_user, c_ws = scope_keys(None, None)
                    cel_scope_clause = "(" + " OR ".join(cel_scope_parts) + ")"
                    for cel_r in conn.execute(
                        f"""
                        SELECT cel.kc_id, cel.entry_id, cel.observed_at, cel.hint_level,
                               cel.answer_revealed, cel.is_correct, cel.confidence,
                               cel.grading_tier, cel.evidence_weight
                        FROM cognitive_evidence_log cel
                        WHERE cel.user_id = ? AND cel.workspace_id = ?
                          AND cel.voided_at IS NULL
                          AND cel.event_kind NOT IN ('undo_reversal', 'fire_credit', 'learner_override')
                          AND cel.grading_tier != 'self_report'
                          AND lower(cel.kc_id) NOT LIKE 'paper:%'
                          AND {cel_scope_clause}
                          AND {cel_dedup_sql}
                        """,  # nosec B608
                        [c_user, c_ws, *cel_scope_params],
                    ).fetchall():
                        ckid_raw = str(cel_r["kc_id"] or "").strip()
                        if not ckid_raw:
                            continue
                        ckid = _resolve_kc_id(ckid_raw)
                        ckid_cf = ckid.casefold()
                        if int(cel_r["hint_level"] or 0) > 0:
                            assisted_by_kc[ckid_cf] = assisted_by_kc.get(ckid_cf, 0) + 1
                        if (
                            int(cel_r["hint_level"] or 0) == 0
                            and int(cel_r["answer_revealed"] or 0) == 0
                            and cel_r["is_correct"] in (0, 1)
                            and float(cel_r["evidence_weight"] or 0.0) > 0
                            and str(cel_r["grading_tier"] or "") in {"deterministic", "sympy", "rubric_verified"}
                        ):
                            ts_o = float(cel_r["observed_at"] or 0.0)
                            prev_fv = cog_first_ver_by_kc.get(ckid_cf)
                            cog_first_ver_by_kc[ckid_cf] = ts_o if prev_fv is None else min(prev_fv, ts_o)
                        if int(cel_r["answer_revealed"] or 0) != 0 or cel_r["is_correct"] not in (0, 1):
                            continue
                        conf_s = str(cel_r["confidence"] or "").strip().lower()
                        prob = {"certain": 0.95, "unsure": 0.70, "guess": 0.35}.get(conf_s)
                        if prob is not None:
                            actual = 1.0 if int(cel_r["is_correct"]) == 1 else 0.0
                            slot_cbm = cbm_by_kc.setdefault(
                                ckid_cf,
                                {
                                    "kc_id": ckid,
                                    "brier_sum": 0.0,
                                    "cbm_n": 0,
                                    "trap_count": 0,
                                    "last_trap_at": 0.0,
                                    "sample_entry_id": None,
                                },
                            )
                            slot_cbm["brier_sum"] += (prob - actual) ** 2
                            slot_cbm["cbm_n"] += 1
                            if (conf_s == "certain" and actual == 0.0) or (actual == 0.0 and prob >= 0.70):
                                slot_cbm["trap_count"] += 1
                                ts_ev = float(cel_r["observed_at"] or 0.0)
                                if ts_ev >= float(slot_cbm["last_trap_at"]):
                                    slot_cbm["last_trap_at"] = ts_ev
                                    if cel_r["entry_id"] is not None:
                                        slot_cbm["sample_entry_id"] = int(cel_r["entry_id"])

                # SQL 4 (Patch #21): Top Misconceptions aggregation
                # Primary: practice_review_events LEFT JOIN practice_attempt_artifacts (via artifact_id)
                has_art = bool(
                    conn.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_attempt_artifacts'"
                    ).fetchone()
                )
                mc_expr = (
                    "COALESCE(NULLIF(e.misconception_code, ''), NULLIF(art.misconception_code, ''), '')"
                    if (has_art and "misconception_code" in ev_cols and "artifact_id" in ev_cols)
                    else (
                        "COALESCE(e.misconception_code, '')"
                        if "misconception_code" in ev_cols
                        else "''"
                    )
                )
                art_join = (
                    "LEFT JOIN practice_attempt_artifacts art ON art.artifact_id = e.artifact_id AND e.artifact_id != ''"
                    if (has_art and "artifact_id" in ev_cols)
                    else ""
                )
                if mc_expr != "''":
                    ev_mc_rows = conn.execute(
                        f"""
                        SELECT {mc_expr} AS mc_code,
                               e.entry_id,
                               e.reviewed_at
                        FROM practice_review_events e
                        JOIN notebook_entries n ON n.id = e.entry_id
                        LEFT JOIN sessions s ON s.id = n.session_id
                        {art_join}
                        WHERE {base_where}
                          AND e.undone_at IS NULL
                          AND e.reviewed_at >= ?
                          AND {mc_expr} != ''
                        ORDER BY e.reviewed_at DESC
                        """,  # nosec B608
                        [*base_params, since_ts],
                    ).fetchall()
                    for mrow in ev_mc_rows:
                        code = str(mrow["mc_code"] or "").strip()
                        if not code:
                            continue
                        bucket = mc_agg.setdefault(
                            code, {"hit_count": 0, "last_hit_at": 0.0, "entries": []}
                        )
                        bucket["hit_count"] += 1
                        bucket["last_hit_at"] = max(
                            bucket["last_hit_at"], float(mrow["reviewed_at"] or 0.0)
                        )
                        eid = int(mrow["entry_id"])
                        if eid not in bucket["entries"] and len(bucket["entries"]) < 5:
                            bucket["entries"].append(eid)

                # Secondary non-practice cognitive_evidence_log only where NOT EXISTS matching practice_review_events.request_id
                if has_cog and (kc_ids_in_scope or is_stem):
                    target_kc_set: set[str] = {k.casefold() for k in kc_ids_in_scope}
                    if is_stem and subj_spec is not None:
                        for mod_s in subj_spec.modules:
                            if clean_mod and mod_s.module_id != clean_mod:
                                continue
                            for kid in mod_s.kc_ids:
                                target_kc_set.add(kid.casefold())
                    if target_kc_set:
                        cel_rows = conn.execute(
                            """
                            SELECT cel.misconception_code, cel.entry_id, cel.observed_at, cel.kc_id
                            FROM cognitive_evidence_log cel
                            WHERE cel.voided_at IS NULL
                              AND COALESCE(cel.misconception_code, '') != ''
                              AND cel.observed_at >= ?
                              AND NOT EXISTS (
                                  SELECT 1 FROM practice_review_events pre
                                  WHERE pre.request_id = cel.source_ref_id
                              )
                            ORDER BY cel.observed_at DESC
                            """,
                            (since_ts,),
                        ).fetchall()
                        for crow in cel_rows:
                            raw_ck = str(crow["kc_id"] or "").strip()
                            res_ck = _resolve_kc_id(raw_ck)
                            if (
                                raw_ck.casefold() not in target_kc_set
                                and res_ck.casefold() not in target_kc_set
                            ):
                                continue
                            code = str(crow["misconception_code"] or "").strip()
                            if not code:
                                continue
                            bucket = mc_agg.setdefault(
                                code, {"hit_count": 0, "last_hit_at": 0.0, "entries": []}
                            )
                            bucket["hit_count"] += 1
                            bucket["last_hit_at"] = max(
                                bucket["last_hit_at"], float(crow["observed_at"] or 0.0)
                            )
                            if crow["entry_id"] is not None:
                                eid = int(crow["entry_id"])
                                if eid not in bucket["entries"] and len(bucket["entries"]) < 5:
                                    bucket["entries"].append(eid)

    # Build modules + KCs diagnosis breakdown
    kc_mc_boost: set[str] = set()
    for code, bucket in mc_agg.items():
        _, _, pre_id = _lookup_misconception_meta(code, language=language)
        if pre_id:
            kc_mc_boost.add(pre_id.casefold())

    def _build_kc_item(
        kid: str,
        name: str,
        mod_id: str,
    ) -> dict[str, Any]:
        cmeta = cards_by_kc.get(kid) or cards_by_kc.get(kid.casefold()) or {}
        kmeta = all_kc_rows.get(kid) or all_kc_rows.get(kid.casefold()) or {}
        p_known = float(kmeta.get("m_live") if kmeta else 0.25)
        tier = str(kmeta.get("epistemic_tier") or "unseen")
        verified = int(kmeta.get("verified_attempts") or 0)
        assisted = int(assisted_by_kc.get(kid.casefold(), 0))
        r_n = int(cmeta.get("r_n") or 0)
        r_avg = round(float(cmeta["r_sum"]) / r_n, 4) if r_n > 0 else None
        due_n = int(cmeta.get("due_count") or 0)
        mis_n = int(cmeta.get("unresolved_mistakes") or 0)
        card_n = int(cmeta.get("card_count") or 0)
        has_mc = (
            tier == "misconception_active"
            or mis_n > 0
            or kid.casefold() in kc_mc_boost
        )
        roi = round(
            (1.0 - p_known) * 0.45
            + (1.0 - (r_avg if r_avg is not None else 0.5)) * 0.30
            + min(1.0, due_n / 3.0) * 0.15
            + (0.10 if has_mc else 0.0),
            4,
        )
        last_ver_ts = kmeta.get("last_verified_at") or kmeta.get("last_evidence_at") or cmeta.get("max_last_review_at")
        stab_days = float(kmeta.get("fsrs_stability_days") or cmeta.get("max_stability") or 0.0)
        elapsed_d = (
            max(0.0, (moment - float(last_ver_ts)) / 86400.0)
            if last_ver_ts is not None
            else None
        )
        first_ver_ts = cog_first_ver_by_kc.get(kid.casefold())
        span_d = (
            max(0.0, (float(last_ver_ts) - float(first_ver_ts)) / 86400.0)
            if (last_ver_ts is not None and first_ver_ts is not None)
            else 0.0
        )
        delayed_ok = bool(
            kmeta.get("transfer_verified")
            or (kmeta.get("closed_book_passed_at") is not None)
            or (verified >= 2 and stab_days >= 14.0 and span_d >= 7.0)
        )
        cbm_s = cbm_by_kc.get(kid.casefold())
        cbm_brier = (cbm_s["brier_sum"] / cbm_s["cbm_n"]) if (cbm_s and cbm_s["cbm_n"] > 0) else None
        overconf_rate = (cbm_s["trap_count"] / cbm_s["cbm_n"]) if (cbm_s and cbm_s["cbm_n"] > 0) else 0.0
        lapses_n = max(int(kmeta.get("fsrs_consecutive_lapses") or 0), int(cmeta.get("max_lapses") or 0))
        conf_res = _compute_kc_confidence_safe(
            p_known=p_known,
            elapsed_days=elapsed_d,
            stability_days=stab_days if stab_days > 0.0 else None,
            verified_attempts=verified,
            assisted_attempts=assisted,
            delayed_verified=delayed_ok,
            pending_confirmation=bool(kmeta.get("pending_confirmation")),
            cbm_brier=cbm_brier,
            overconfident_rate=overconf_rate,
            recent_lapses=lapses_n,
        )
        resolved_name = name
        if not resolved_name or _is_minted_kc_id(resolved_name):
            resolved_name = (
                kc_display_names.get(kid.casefold())
                or str(kmeta.get("display_name") or "")
                or kid
            )
        return {
            "kc_id": kid,
            "name": resolved_name,
            "module_id": mod_id,
            "bkt_p_known": round(p_known, 4),
            "retrievability": r_avg,
            "epistemic_tier": tier,
            "confidence": conf_res["confidence"],
            "confidence_tier": conf_res["confidence_tier"],
            "card_count": card_n,
            "due_count": due_n,
            "unresolved_mistakes": mis_n,
            "verified_attempts": verified,
            "roi_score": roi,
            "fire_implicit_credited": bool(cmeta.get("fire_implicit_credited")),
            "fire_last_credited_at": cmeta.get("fire_last_credited_at"),
            "fire_consecutive_implicit": int(cmeta.get("fire_consecutive_implicit") or 0),
        }

    modules_out: list[dict[str, Any]] = []
    all_subject_kc_items: list[dict[str, Any]] = []
    covered_kc_count = 0
    total_kc_count = 0
    subj_m_sum = 0.0

    if subj_spec is not None and registry is not None:
        atlas_mods = sorted(subj_spec.modules, key=lambda m: m.order)
        if clean_mod:
            atlas_mods = [m for m in atlas_mods if m.module_id == clean_mod]
        seen_kids: set[str] = set()
        for mod_s in atlas_mods:
            mid = mod_s.module_id
            mod_kcs: list[dict[str, Any]] = []
            m_cov = 0
            m_sum = 0.0
            m_due = 0
            m_mis = 0
            for raw_kid in mod_s.kc_ids:
                spec = _lookup_atlas_kc_lazy(
                    registry, raw_kid, target_subject_id=clean_subj, local_cf=subj_kc_cf
                )
                kid = raw_kid.casefold()
                seen_kids.add(kid)
                seen_kids.add(raw_kid)
                item = _build_kc_item(
                    kid,
                    spec.name_zh if spec is not None else raw_kid,
                    mid,
                )
                if (
                    item["card_count"] > 0
                    or item["verified_attempts"] > 0
                    or kid in all_kc_rows
                    or kid.casefold() in all_kc_rows
                ):
                    m_cov += 1
                    m_sum += item["bkt_p_known"]
                m_due += item["due_count"]
                m_mis += item["unresolved_mistakes"]
                mod_kcs.append(item)
                all_subject_kc_items.append(item)

            # Include any extra cards whose module_id matches mod_s.module_id but whose kc wasn't in atlas_mods
            for c_kid, cmeta in cards_by_kc.items():
                if cmeta.get("module_id") == mid and c_kid not in seen_kids and c_kid.casefold() not in seen_kids:
                    seen_kids.add(c_kid)
                    c_name = kc_display_names.get(c_kid.casefold(), c_kid)
                    item = _build_kc_item(c_kid, c_name, mid)
                    m_cov += 1
                    m_sum += item["bkt_p_known"]
                    m_due += item["due_count"]
                    m_mis += item["unresolved_mistakes"]
                    mod_kcs.append(item)
                    all_subject_kc_items.append(item)

            mod_kcs.sort(key=lambda x: (-x["roi_score"], x["bkt_p_known"], x["kc_id"]))
            ev_c = module_ev_counts.get(
                mid, {"independent": 0, "pending": 0, "hinted": 0, "revealed": 0, "unmastered": 0}
            )
            m_tot = len(mod_s.kc_ids)
            m_avg_m, m_cov_avg_m = _honest_mastery_pct(m_sum, m_cov, m_tot)
            modules_out.append(
                {
                    "module_id": mid,
                    "name": mod_s.name_zh,
                    "order": mod_s.order,
                    "total_kcs": m_tot,
                    "covered_kcs": m_cov,
                    "avg_mastery_pct": m_avg_m,
                    "covered_avg_mastery_pct": m_cov_avg_m,
                    "due_count": m_due,
                    "unresolved_mistakes": m_mis,
                    "evidence_counts": ev_c,
                    "kcs": mod_kcs,
                }
            )
            total_kc_count += len(mod_s.kc_ids)
            covered_kc_count += m_cov
            subj_m_sum += m_sum
    else:
        # Custom carrier / uncategorized: group by module_id present in cards
        by_mod: dict[str, list[str]] = {}
        for kid, cmeta in cards_by_kc.items():
            by_mod.setdefault(str(cmeta.get("module_id") or ""), []).append(kid)
        if not by_mod and clean_mod:
            by_mod[clean_mod] = []
        for idx, (mid, kids) in enumerate(sorted(by_mod.items()), start=1):
            mod_kcs = [_build_kc_item(kid, kc_display_names.get(kid.casefold(), kid), mid) for kid in kids]
            mod_kcs.sort(key=lambda x: (-x["roi_score"], x["bkt_p_known"], x["kc_id"]))
            m_cov = len(mod_kcs)
            m_sum = sum(x["bkt_p_known"] for x in mod_kcs)
            m_due = sum(x["due_count"] for x in mod_kcs)
            m_mis = sum(x["unresolved_mistakes"] for x in mod_kcs)
            all_subject_kc_items.extend(mod_kcs)
            ev_c = module_ev_counts.get(
                mid, {"independent": 0, "pending": 0, "hinted": 0, "revealed": 0, "unmastered": 0}
            )
            c_avg_m, c_cov_avg_m = _honest_mastery_pct(m_sum, m_cov, m_cov)
            modules_out.append(
                {
                    "module_id": mid,
                    "name": mid or "默认章节",
                    "order": idx,
                    "total_kcs": m_cov,
                    "covered_kcs": m_cov,
                    "avg_mastery_pct": c_avg_m,
                    "covered_avg_mastery_pct": c_cov_avg_m,
                    "due_count": m_due,
                    "unresolved_mistakes": m_mis,
                    "evidence_counts": ev_c,
                    "kcs": mod_kcs,
                }
            )
            total_kc_count += m_cov
            covered_kc_count += m_cov
            subj_m_sum += m_sum

    # Top Misconceptions ranked list
    top_misconceptions: list[dict[str, Any]] = []
    for code, bucket in sorted(
        mc_agg.items(), key=lambda kv: (-kv[1]["hit_count"], -kv[1]["last_hit_at"], kv[0])
    )[:12]:
        tag, bridge, pre_atlas = _lookup_misconception_meta(code, language=language)
        top_misconceptions.append(
            {
                "code": code,
                "tag": tag,
                "bridge": bridge,
                "hit_count": int(bucket["hit_count"]),
                "last_hit_at": float(bucket["last_hit_at"]),
                "prerequisite_atlas_id": pre_atlas,
                "sample_entry_ids": list(bucket["entries"]),
                "sample_entries": [
                    {"entry_id": int(eid), "content_workspace_id": content_workspace_id}
                    for eid in bucket["entries"]
                ],
            }
        )

    # Cross-grade / cross-subject Prerequisite Root-Cause Chains for weakest Top 12 KCs
    weak_candidates = [
        k
        for k in sorted(all_subject_kc_items, key=lambda x: (-x["roi_score"], x["bkt_p_known"]))
        if (
            k["card_count"] > 0
            or k["verified_attempts"] > 0
            or k["kc_id"] in all_kc_rows
            or k["kc_id"].casefold() in all_kc_rows
        )
        and (
            k["bkt_p_known"] < 0.70
            or k["epistemic_tier"] in {"misconception_active", "learning", "mastered_decaying"}
            or k["unresolved_mistakes"] > 0
        )
    ][:12]
    prereq_root_causes: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, str]] = set()
    triggered_mc_by_prereq: dict[str, str] = {
        m["prerequisite_atlas_id"].casefold(): m["code"]
        for m in top_misconceptions
        if m.get("prerequisite_atlas_id")
    }

    diag_summaries: dict[str, dict[str, Any]] = {}
    if registry is not None and callable(getattr(registry, "get_subject_module_summaries", None)):
        diag_summaries = registry.get_subject_module_summaries()

    for wk in weak_candidates:
        wk_id = wk["kc_id"]
        hops_map: dict[str, int] = {}
        if registry is not None:
            atlas_spec = _lookup_atlas_kc_lazy(
                registry, wk_id, target_subject_id=clean_subj, local_cf=subj_kc_cf
            )
            if atlas_spec is not None:
                hops_map = registry.get_reverse_prereq_hops(atlas_spec.atlas_kc_id, max_hops=2)
        for src_id in graph_prereq_edges.get(wk_id, []):
            hops_map.setdefault(src_id, 1)

        for pre_id, hop in hops_map.items():
            if (wk_id, pre_id) in seen_pairs:
                continue
            pre_state = all_kc_rows.get(pre_id) or all_kc_rows.get(pre_id.casefold())
            pre_m = float(pre_state["m_live"]) if pre_state is not None else None
            # Only surface prereqs with mastery < 0.72 or unseen
            if pre_m is not None and pre_m >= 0.72:
                continue
            seen_pairs.add((wk_id, pre_id))
            pre_spec = _lookup_atlas_kc_lazy(
                registry, pre_id, target_subject_id=clean_subj, local_cf=subj_kc_cf
            )
            pre_subj_id = pre_spec.subject_id if pre_spec is not None else clean_subj
            pre_subj_name = pre_subj_id
            if pre_subj_id in diag_summaries:
                pre_subj_name = str(diag_summaries[pre_subj_id].get("name_zh") or pre_subj_id)
            elif registry is not None and pre_subj_id in STEM_SUBJECT_GRADE_BAND:
                pre_subj_spec = _lookup_atlas_subject(registry, pre_subj_id)
                if pre_subj_spec is not None:
                    pre_subj_name = pre_subj_spec.name_zh
            pre_name = (
                pre_spec.name_zh
                if pre_spec is not None
                else str((pre_state or {}).get("display_name") or pre_id)
            )
            trig_code = triggered_mc_by_prereq.get(pre_id.casefold(), "")
            rec_path = path_by_kc.get(pre_id.casefold()) or path_by_subj.get(pre_subj_id, "")
            prereq_root_causes.append(
                {
                    "weak_kc_id": wk_id,
                    "weak_kc_name": wk["name"],
                    "weak_module_id": wk["module_id"],
                    "prereq_kc_id": pre_id,
                    "prereq_kc_name": pre_name,
                    "prereq_subject_id": pre_subj_id,
                    "prereq_subject_name": pre_subj_name,
                    "hop_depth": 1 if int(hop) <= 1 else 2,
                    "prereq_mastery_pct": int(round(pre_m * 100.0)) if pre_m is not None else None,
                    "trigger_misconception_code": trig_code,
                    "recommended_detour_path_id": rec_path,
                    "_sort_cross": 0 if pre_subj_id != clean_subj else 1,
                    "_sort_mc": 0 if trig_code else 1,
                }
            )

    prereq_root_causes.sort(
        key=lambda x: (
            x["_sort_mc"],
            x["hop_depth"],
            x["_sort_cross"],
            x["prereq_mastery_pct"] if x["prereq_mastery_pct"] is not None else -1,
        )
    )
    for item in prereq_root_causes:
        item.pop("_sort_cross", None)
        item.pop("_sort_mc", None)
    prereq_root_causes = prereq_root_causes[:10]

    if subj_spec is not None:
        subject_name = subj_spec.name_zh
    elif is_uncat:
        subject_name = "未归类待整理"
    elif clean_subj.startswith("course:"):
        subject_name = custom_title or clean_subj[7:]
    else:
        subject_name = custom_title or clean_subj

    kc_item_by_cf = {item["kc_id"].casefold(): item for item in all_subject_kc_items}
    overconfident_top5: list[dict[str, Any]] = []
    for kid_cf, cbm_s in cbm_by_kc.items():
        if int(cbm_s.get("trap_count") or 0) <= 0:
            continue
        kitem = kc_item_by_cf.get(kid_cf)
        raw_kid = kitem["kc_id"] if kitem is not None else _resolve_kc_id(str(cbm_s["kc_id"]))
        kname = kitem["name"] if kitem is not None else ""
        if (not kname or _is_minted_kc_id(kname)) and registry is not None:
            aspec = _lookup_atlas_kc_lazy(
                registry, raw_kid, target_subject_id=clean_subj, local_cf=subj_kc_cf
            )
            if aspec is not None:
                kname = aspec.name_zh
        if not kname or _is_minted_kc_id(kname):
            kname = (
                kc_display_names.get(raw_kid.casefold())
                or kc_display_names.get(kid_cf)
                or str((all_kc_rows.get(raw_kid.casefold()) or {}).get("display_name") or "")
            )
        if not kname:
            kname = raw_kid
        cbm_n = max(1, int(cbm_s["cbm_n"]))
        trap_n = int(cbm_s["trap_count"])
        overconfident_top5.append(
            {
                "kc_id": raw_kid,
                "kc_name": kname,
                "module_id": (kitem["module_id"] if kitem is not None else kc_to_mod.get(kid_cf, "")),
                "trap_count": trap_n,
                "cbm_samples": cbm_n,
                "overconfident_rate": round(trap_n / cbm_n, 3),
                "last_trap_at": float(cbm_s.get("last_trap_at") or 0.0),
                "sample_entry_id": cbm_s.get("sample_entry_id"),
                "content_workspace_id": content_workspace_id,
            }
        )
    overconfident_top5.sort(
        key=lambda x: (-x["trap_count"], -x["overconfident_rate"], -x["last_trap_at"], x["kc_id"])
    )
    overconfident_top5 = overconfident_top5[:5]

    covered_conf_vals = [
        float(x["confidence"])
        for x in all_subject_kc_items
        if (
            x["card_count"] > 0
            or x["verified_attempts"] > 0
            or x["kc_id"] in all_kc_rows
            or x["kc_id"].casefold() in all_kc_rows
            or x["epistemic_tier"] != "unseen"
        )
    ]
    kpi_conf = round(sum(covered_conf_vals) / len(covered_conf_vals), 4) if covered_conf_vals else 0.0
    kpi_conf_tier = "high" if kpi_conf >= 0.78 else ("medium" if kpi_conf >= 0.48 else "low")

    daily_trend: list[dict[str, Any]] = []
    for bucket in trend_buckets.values():
        g_n = int(bucket["graded"])
        c_n = int(bucket["correct"])
        daily_trend.append(
            {
                "date": bucket["date"],
                "attempts": int(bucket["attempts"]),
                "graded": g_n,
                "correct": c_n,
                "accuracy_pct": round((c_n / g_n) * 100.0, 1) if g_n > 0 else None,
            }
        )

    s_avg_m, s_cov_avg_m = _honest_mastery_pct(subj_m_sum, covered_kc_count, total_kc_count)
    kpis: dict[str, Any] = {
        "covered_kcs": covered_kc_count,
        "total_kcs": total_kc_count,
        "avg_mastery_pct": s_avg_m,
        "covered_avg_mastery_pct": s_cov_avg_m,
        "avg_r_pct": int(round((subj_r_sum / subj_r_n) * 100.0)) if subj_r_n > 0 else None,
        "independent_accuracy_pct": (
            round((indep_correct / indep_graded) * 100.0, 1) if indep_graded > 0 else None
        ),
        "independent_graded": indep_graded,
        "window_independent_graded": indep_graded,
        "due_count": total_due,
        "unresolved_mistakes": unresolved_mistakes,
        "leech_count": leech_count,
        "confidence": kpi_conf,
        "confidence_tier": kpi_conf_tier,
    }
    m0_summary = _load_m0_micro_pack_summary(clean_subj)
    if m0_summary is not None:
        kpis["m0_micro_pack"] = m0_summary
    return {
        "subject_id": clean_subj,
        "subject_name": subject_name,
        "grade_band": grade_band,
        "days": eff_days,
        "kpis": kpis,
        "daily_trend": daily_trend,
        "modules": modules_out,
        "top_misconceptions": top_misconceptions,
        "prereq_root_causes": prereq_root_causes,
        "overconfident_top5": overconfident_top5,
    }


async def get_subject_diagnosis_multi(
    *,
    subject_id: str,
    module_id: str = "",
    days: int = 30,
    language: str = "zh",
    timezone: str = "UTC",
    now: float | None = None,
) -> dict[str, Any]:
    """Aggregate `get_subject_diagnosis` across all active workspaces (Fix 16-1 / F6)."""
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids
    from deeptutor.services.session import get_sqlite_session_store

    acc_id, allowed_key, allowed_snapshot = _cache_scope_identity()
    now_bucket = float(now) if now is not None else None
    lock_key = (
        "diagnosis_multi",
        acc_id,
        allowed_key,
        str(subject_id or "").strip(),
        str(module_id or "").strip(),
        7 if int(days or 30) <= 7 else 30,
        str(language or "zh").strip(),
        str(timezone or "UTC").strip(),
    )
    cache_key = (*lock_key, now_bucket)
    layouts = _resolve_workspace_store_layouts()
    current_sigs = _workspace_db_signatures(layouts)
    now_mono = time.monotonic()
    cached_result = _multi_read_cache_get(cache_key, current_sigs, now_mono)
    if cached_result is not None:
        return cached_result

    async with _get_singleflight_lock(lock_key):
        layouts = _resolve_workspace_store_layouts()
        current_sigs = _workspace_db_signatures(layouts)
        now_mono = time.monotonic()
        cached_result = _multi_read_cache_get(cache_key, current_sigs, now_mono)
        if cached_result is not None:
            return cached_result

        moment = time.time() if now is None else float(now)

        if len(layouts) == 1:
            from deeptutor.services.workspace.context import workspace_context

            ws_id, ws_name, scope, db_path, _ldb_p, learning_dir = layouts[0]
            ctx_target = scope if scope is not None else ws_id
            try:
                with workspace_context(ctx_target):
                    diag_row = await asyncio.to_thread(
                        get_subject_diagnosis,
                        db_path,
                        subject_id=subject_id,
                        module_id=module_id,
                        days=days,
                        language=language,
                        timezone=timezone,
                        now=moment,
                        allowed_material_ids=allowed_snapshot,
                        content_workspace_id=ws_id,
                        learning_dir=learning_dir,
                    )
                single = {
                    **diag_row,
                    "content_workspace_id": ws_id,
                    "content_workspace_name": ws_name,
                    "unavailable_workspaces": [],
                }
            except Exception:  # noqa: BLE001
                logger.warning(
                    "Workspace navigation index unavailable: %s", ws_id, exc_info=True
                )
                fallback_db = Path(get_sqlite_session_store().db_path)
                empty = await asyncio.to_thread(
                    get_subject_diagnosis,
                    fallback_db,
                    subject_id=subject_id,
                    module_id=module_id,
                    days=days,
                    language=language,
                    timezone=timezone,
                    now=moment,
                )
                empty["unavailable_workspaces"] = [ws_id]
                return empty
            post_sigs = _workspace_db_signatures(layouts)
            _multi_read_cache_set(cache_key, post_sigs, single)
            return single

        async def _read_ws(
            ws_id: str, ws_name: str, db_path: Path, learning_dir: Path
        ) -> dict[str, Any]:
            diag_row = await asyncio.to_thread(
                get_subject_diagnosis,
                db_path,
                subject_id=subject_id,
                module_id=module_id,
                days=days,
                language=language,
                timezone=timezone,
                now=moment,
                allowed_material_ids=allowed_snapshot,
                content_workspace_id=ws_id,
                learning_dir=learning_dir,
            )
            return {
                **diag_row,
                "content_workspace_id": ws_id,
                "content_workspace_name": ws_name,
            }

        rows, unavailable = await _read_workspace_indexes_concurrent(
            _read_ws, max_concurrency=4, layouts=layouts
        )
        if not rows:
            from deeptutor.services.session import get_sqlite_session_store

            db_path = Path(get_sqlite_session_store().db_path)
            empty = await asyncio.to_thread(
                get_subject_diagnosis,
                db_path,
                subject_id=subject_id,
                module_id=module_id,
                days=days,
                language=language,
                timezone=timezone,
                now=moment,
            )
            empty["unavailable_workspaces"] = unavailable
            return empty

        if len(rows) == 1:
            single = dict(rows[0])
            single["unavailable_workspaces"] = unavailable
            post_sigs = _workspace_db_signatures(layouts)
            _multi_read_cache_set(cache_key, post_sigs, single)
            return single

        base = rows[0]
        ev_keys = ("independent", "pending", "hinted", "revealed", "unmastered")
        tier_rank = {
            "misconception_active": 5,
            "learning": 4,
            "pending_confirmation": 3,
            "verified": 2,
            "mastered": 2,
            "unseen": 0,
        }

        mod_slots: dict[str, dict[str, Any]] = {}
        mod_kc_slots: dict[str, dict[str, list[dict[str, Any]]]] = {}
        mc_slots: dict[str, dict[str, Any]] = {}
        prereq_slots: dict[tuple[str, str], dict[str, Any]] = {}
        overconf_slots: dict[tuple[str, str, int | None], dict[str, Any]] = {}

        indep_graded_sum = 0
        indep_correct_est = 0.0
        total_due = 0
        unresolved_mistakes = 0
        leech_count = 0
        subject_name = str(base.get("subject_name") or subject_id)

        for ws_diag in rows:
            ws_name = str(ws_diag.get("subject_name") or "")
            if ws_name and ws_name != subject_id and subject_name == subject_id:
                subject_name = ws_name
            kpi = ws_diag.get("kpis") or {}
            ig = int(kpi.get("independent_graded") or 0)
            ia = kpi.get("independent_accuracy_pct")
            indep_graded_sum += ig
            if ia is not None and ig > 0:
                indep_correct_est += (float(ia) / 100.0) * ig
            total_due += int(kpi.get("due_count") or 0)
            unresolved_mistakes += int(kpi.get("unresolved_mistakes") or 0)
            leech_count += int(kpi.get("leech_count") or 0)

            for mod in ws_diag.get("modules") or []:
                mid = str(mod.get("module_id") or "")
                ms = mod_slots.get(mid)
                if ms is None:
                    ms = {
                        "module_id": mid,
                        "name": mod.get("name") or mid,
                        "order": int(mod.get("order") or 0),
                        "evidence_counts": {k: 0 for k in ev_keys},
                    }
                    mod_slots[mid] = ms
                    mod_kc_slots[mid] = {}
                ev = mod.get("evidence_counts") or {}
                for k in ev_keys:
                    ms["evidence_counts"][k] += int(ev.get(k) or 0)
                for kc in mod.get("kcs") or []:
                    kid = str(kc.get("kc_id") or "")
                    mod_kc_slots[mid].setdefault(kid, []).append(kc)

            for mc in ws_diag.get("top_misconceptions") or []:
                code = str(mc.get("code") or "")
                if not code:
                    continue
                slot = mc_slots.get(code)
                if slot is None:
                    slot = {
                        "code": code,
                        "tag": mc.get("tag") or code,
                        "bridge": mc.get("bridge") or "",
                        "hit_count": 0,
                        "last_hit_at": 0.0,
                        "prerequisite_atlas_id": mc.get("prerequisite_atlas_id") or "",
                        "sample_entries": [],
                        "_seen_entries": set(),
                    }
                    mc_slots[code] = slot
                slot["hit_count"] += int(mc.get("hit_count") or 0)
                slot["last_hit_at"] = max(slot["last_hit_at"], float(mc.get("last_hit_at") or 0.0))
                entries = mc.get("sample_entries") or [
                    {
                        "entry_id": int(eid),
                        "content_workspace_id": str(ws_diag.get("content_workspace_id") or ""),
                    }
                    for eid in (mc.get("sample_entry_ids") or [])
                ]
                for se in entries:
                    eid = int(se["entry_id"])
                    ws_eid = str(se.get("content_workspace_id") or "")
                    key_pair = (eid, ws_eid)
                    if key_pair not in slot["_seen_entries"] and len(slot["sample_entries"]) < 5:
                        slot["_seen_entries"].add(key_pair)
                        slot["sample_entries"].append(
                            {"entry_id": eid, "content_workspace_id": ws_eid}
                        )

            for rc in ws_diag.get("prereq_root_causes") or []:
                pk = (str(rc.get("weak_kc_id") or ""), str(rc.get("prereq_kc_id") or ""))
                existing_rc = prereq_slots.get(pk)
                if existing_rc is None:
                    prereq_slots[pk] = dict(rc)
                else:
                    if not existing_rc.get("recommended_detour_path_id") and rc.get("recommended_detour_path_id"):
                        existing_rc["recommended_detour_path_id"] = rc["recommended_detour_path_id"]
                    if existing_rc.get("prereq_mastery_pct") is None and rc.get("prereq_mastery_pct") is not None:
                        existing_rc["prereq_mastery_pct"] = rc["prereq_mastery_pct"]
                    elif (
                        existing_rc.get("prereq_mastery_pct") is not None
                        and rc.get("prereq_mastery_pct") is not None
                    ):
                        existing_rc["prereq_mastery_pct"] = min(
                            existing_rc["prereq_mastery_pct"], rc["prereq_mastery_pct"]
                        )
                    if not existing_rc.get("trigger_misconception_code") and rc.get("trigger_misconception_code"):
                        existing_rc["trigger_misconception_code"] = rc["trigger_misconception_code"]

            for oc in ws_diag.get("overconfident_top5") or []:
                ok_key = (
                    str(oc.get("kc_id") or "").casefold(),
                    str(oc.get("content_workspace_id") or ws_diag.get("content_workspace_id") or ""),
                    oc.get("sample_entry_id"),
                )
                ex_oc = overconf_slots.get(ok_key)
                if ex_oc is None:
                    overconf_slots[ok_key] = dict(oc)
                else:
                    ex_oc["trap_count"] = int(ex_oc.get("trap_count") or 0) + int(oc.get("trap_count") or 0)
                    ex_oc["cbm_samples"] = int(ex_oc.get("cbm_samples") or 0) + int(oc.get("cbm_samples") or 0)
                    ex_oc["last_trap_at"] = max(
                        float(ex_oc.get("last_trap_at") or 0.0), float(oc.get("last_trap_at") or 0.0)
                    )
                    ex_oc["overconfident_rate"] = round(
                        ex_oc["trap_count"] / max(1, ex_oc["cbm_samples"]), 3
                    )

        kc_mc_boost: set[str] = set()
        top_misconceptions: list[dict[str, Any]] = []
        for slot in sorted(
            mc_slots.values(), key=lambda s: (-s["hit_count"], -s["last_hit_at"], s["code"])
        )[:12]:
            slot.pop("_seen_entries", None)
            sample_entries = slot["sample_entries"]
            slot["sample_entry_ids"] = [int(se["entry_id"]) for se in sample_entries]
            if slot.get("prerequisite_atlas_id"):
                kc_mc_boost.add(str(slot["prerequisite_atlas_id"]).casefold())
            top_misconceptions.append(slot)

        modules_out: list[dict[str, Any]] = []
        all_subject_kc_items: list[dict[str, Any]] = []
        total_kc_count = 0
        covered_kc_count = 0
        subj_m_sum = 0.0
        subj_r_sum = 0.0
        subj_r_n = 0

        for mid, ms in sorted(mod_slots.items(), key=lambda kv: (int(kv[1]["order"]), kv[0])):
            mod_kcs: list[dict[str, Any]] = []
            m_cov = 0
            m_sum = 0.0
            m_due = 0
            m_mis = 0
            for kid, occs in mod_kc_slots.get(mid, {}).items():
                active = [
                    k
                    for k in occs
                    if int(k.get("card_count") or 0) > 0
                    or int(k.get("verified_attempts") or 0) > 0
                    or str(k.get("epistemic_tier") or "unseen") != "unseen"
                    or int(k.get("unresolved_mistakes") or 0) > 0
                ]
                if not active:
                    merged_kc = dict(occs[0])
                elif len(active) == 1:
                    merged_kc = dict(active[0])
                else:
                    card_n = sum(int(k.get("card_count") or 0) for k in active)
                    due_n = sum(int(k.get("due_count") or 0) for k in active)
                    mis_n = sum(int(k.get("unresolved_mistakes") or 0) for k in active)
                    ver_n = sum(int(k.get("verified_attempts") or 0) for k in active)
                    p_wt = sum(
                        float(k.get("bkt_p_known") or 0.25)
                        * max(1, int(k.get("card_count") or 0) + int(k.get("verified_attempts") or 0))
                        for k in active
                    )
                    p_den = sum(
                        max(1, int(k.get("card_count") or 0) + int(k.get("verified_attempts") or 0))
                        for k in active
                    )
                    p_known = round(p_wt / max(1, p_den), 4)
                    r_pairs = [
                        (float(k["retrievability"]), max(1, int(k.get("card_count") or 0)))
                        for k in active
                        if k.get("retrievability") is not None
                    ]
                    r_avg = (
                        round(sum(rv * rw for rv, rw in r_pairs) / sum(rw for _, rw in r_pairs), 4)
                        if r_pairs
                        else None
                    )
                    best_tier = max(
                        (str(k.get("epistemic_tier") or "unseen") for k in active),
                        key=lambda tr: tier_rank.get(tr, 1),
                    )
                    if mis_n > 0 and tier_rank.get(best_tier, 0) < tier_rank["misconception_active"]:
                        best_tier = "misconception_active"
                    has_mc = (
                        best_tier == "misconception_active"
                        or mis_n > 0
                        or kid.casefold() in kc_mc_boost
                    )
                    roi = round(
                        (1.0 - p_known) * 0.45
                        + (1.0 - (r_avg if r_avg is not None else 0.5)) * 0.30
                        + min(1.0, due_n / 3.0) * 0.15
                        + (0.10 if has_mc else 0.0),
                        4,
                    )
                    last_cred_vals = [
                        float(k["fire_last_credited_at"])
                        for k in active
                        if k.get("fire_last_credited_at") is not None
                    ]
                    c_wt = sum(
                        float(k.get("confidence") or 0.0)
                        * max(1, int(k.get("card_count") or 0) + int(k.get("verified_attempts") or 0))
                        for k in active
                    )
                    conf_val = round(c_wt / max(1, p_den), 4)
                    conf_tier_val = "high" if conf_val >= 0.78 else ("medium" if conf_val >= 0.48 else "low")
                    merged_kc = {
                        "kc_id": kid,
                        "name": active[0].get("name") or kid,
                        "module_id": mid,
                        "bkt_p_known": p_known,
                        "retrievability": r_avg,
                        "epistemic_tier": best_tier,
                        "confidence": conf_val,
                        "confidence_tier": conf_tier_val,
                        "card_count": card_n,
                        "due_count": due_n,
                        "unresolved_mistakes": mis_n,
                        "verified_attempts": ver_n,
                        "roi_score": roi,
                        "fire_implicit_credited": any(bool(k.get("fire_implicit_credited")) for k in active),
                        "fire_last_credited_at": max(last_cred_vals) if last_cred_vals else None,
                        "fire_consecutive_implicit": max(
                            int(k.get("fire_consecutive_implicit") or 0) for k in active
                        ),
                    }

                is_cov = (
                    int(merged_kc.get("card_count") or 0) > 0
                    or int(merged_kc.get("verified_attempts") or 0) > 0
                    or str(merged_kc.get("epistemic_tier") or "unseen") != "unseen"
                    or int(merged_kc.get("unresolved_mistakes") or 0) > 0
                )
                if is_cov:
                    m_cov += 1
                    m_sum += float(merged_kc.get("bkt_p_known") or 0.25)
                if merged_kc.get("retrievability") is not None and int(merged_kc.get("card_count") or 0) > 0:
                    c_w = int(merged_kc["card_count"])
                    subj_r_sum += float(merged_kc["retrievability"]) * c_w
                    subj_r_n += c_w
                m_due += int(merged_kc.get("due_count") or 0)
                m_mis += int(merged_kc.get("unresolved_mistakes") or 0)
                mod_kcs.append(merged_kc)
                all_subject_kc_items.append(merged_kc)

            mod_kcs.sort(key=lambda x: (-x["roi_score"], x["bkt_p_known"], x["kc_id"]))
            m_tot = len(mod_kcs)
            m_avg_m, m_cov_avg_m = _honest_mastery_pct(m_sum, m_cov, m_tot)
            modules_out.append(
                {
                    "module_id": mid,
                    "name": ms["name"],
                    "order": ms["order"],
                    "total_kcs": m_tot,
                    "covered_kcs": m_cov,
                    "avg_mastery_pct": m_avg_m,
                    "covered_avg_mastery_pct": m_cov_avg_m,
                    "due_count": m_due,
                    "unresolved_mistakes": m_mis,
                    "evidence_counts": ms["evidence_counts"],
                    "kcs": mod_kcs,
                }
            )
            total_kc_count += m_tot
            covered_kc_count += m_cov
            subj_m_sum += m_sum

        clean_subj = str(base.get("subject_id") or subject_id)
        prereq_root_causes = sorted(
            prereq_slots.values(),
            key=lambda x: (
                0 if x.get("trigger_misconception_code") else 1,
                int(x.get("hop_depth") or 1),
                0 if x.get("prereq_subject_id") != clean_subj else 1,
                x["prereq_mastery_pct"] if x.get("prereq_mastery_pct") is not None else -1,
            ),
        )[:10]

        overconfident_top5 = sorted(
            overconf_slots.values(),
            key=lambda x: (
                -int(x.get("trap_count") or 0),
                -float(x.get("overconfident_rate") or 0.0),
                -float(x.get("last_trap_at") or 0.0),
                str(x.get("kc_id") or ""),
            ),
        )[:5]
        cov_confs = [
            float(x.get("confidence") or 0.0)
            for x in all_subject_kc_items
            if (
                int(x.get("card_count") or 0) > 0
                or int(x.get("verified_attempts") or 0) > 0
                or str(x.get("epistemic_tier") or "unseen") != "unseen"
                or int(x.get("unresolved_mistakes") or 0) > 0
            )
        ]
        kpi_conf = round(sum(cov_confs) / len(cov_confs), 4) if cov_confs else 0.0
        kpi_conf_tier = "high" if kpi_conf >= 0.78 else ("medium" if kpi_conf >= 0.48 else "low")

        trend_merged: dict[str, dict[str, int]] = {}
        for ws_diag in rows:
            for pt in ws_diag.get("daily_trend") or []:
                d_key = str(pt.get("date") or "")
                if not d_key:
                    continue
                slot_t = trend_merged.setdefault(d_key, {"attempts": 0, "graded": 0, "correct": 0})
                slot_t["attempts"] += int(pt.get("attempts") or 0)
                slot_t["graded"] += int(pt.get("graded") or 0)
                slot_t["correct"] += int(pt.get("correct") or 0)

        daily_trend: list[dict[str, Any]] = []
        for d_key in sorted(trend_merged.keys()):
            st = trend_merged[d_key]
            g_n = st["graded"]
            c_n = st["correct"]
            daily_trend.append(
                {
                    "date": d_key,
                    "attempts": st["attempts"],
                    "graded": g_n,
                    "correct": c_n,
                    "accuracy_pct": round((c_n / g_n) * 100.0, 1) if g_n > 0 else None,
                }
            )

        if daily_trend:
            indep_graded_final = sum(pt["graded"] for pt in daily_trend)
            indep_correct_final = sum(pt["correct"] for pt in daily_trend)
            indep_acc_final = (
                round((indep_correct_final / indep_graded_final) * 100.0, 1)
                if indep_graded_final > 0
                else None
            )
        else:
            indep_graded_final = indep_graded_sum
            indep_acc_final = (
                round((indep_correct_est / indep_graded_sum) * 100.0, 1)
                if indep_graded_sum > 0
                else None
            )

        s_avg_m, s_cov_avg_m = _honest_mastery_pct(subj_m_sum, covered_kc_count, total_kc_count)
        kpis: dict[str, Any] = {
            "covered_kcs": covered_kc_count,
            "total_kcs": total_kc_count,
            "avg_mastery_pct": s_avg_m,
            "covered_avg_mastery_pct": s_cov_avg_m,
            "avg_r_pct": int(round((subj_r_sum / subj_r_n) * 100.0)) if subj_r_n > 0 else None,
            "independent_accuracy_pct": indep_acc_final,
            "independent_graded": indep_graded_final,
            "window_independent_graded": indep_graded_final,
            "due_count": total_due,
            "unresolved_mistakes": unresolved_mistakes,
            "leech_count": leech_count,
            "confidence": kpi_conf,
            "confidence_tier": kpi_conf_tier,
        }
        m0_summary = _load_m0_micro_pack_summary(clean_subj)
        if m0_summary is not None:
            kpis["m0_micro_pack"] = m0_summary
        result = {
            "subject_id": clean_subj,
            "subject_name": subject_name,
            "grade_band": base.get("grade_band") or "custom",
            "days": int(base.get("days") or (7 if int(days or 30) <= 7 else 30)),
            "kpis": kpis,
            "daily_trend": daily_trend,
            "modules": modules_out,
            "top_misconceptions": top_misconceptions,
            "prereq_root_causes": prereq_root_causes,
            "overconfident_top5": overconfident_top5,
            "unavailable_workspaces": unavailable,
        }
        post_sigs = _workspace_db_signatures(layouts)
        _multi_read_cache_set(cache_key, post_sigs, result)
        return result


def _is_detour_target_folded(
    progress: Any,
    eff_target_kc: str,
    raw_target_kc: str = "",
    prereq_spec: Any | None = None,
) -> bool:
    """Return True if the target KC is folded on *progress* (explicitly or via tier)."""
    folded_raw = {
        str(x).strip()
        for x in (getattr(progress, "folded_kc_ids", None) or [])
        if str(x).strip()
    }
    folded_cf = {x.casefold() for x in folded_raw}
    for cand in (eff_target_kc, raw_target_kc):
        c = str(cand or "").strip()
        if c and (c in folded_raw or c.casefold() in folded_cf):
            return True

    prog_subj = str(getattr(progress, "atlas_subject_id", "") or "").strip()
    ext_kcs: set[str] = set()
    kp_tier: str | None = None
    for mod in getattr(progress, "modules", None) or []:
        mod_id = str(getattr(mod, "id", "") or "")
        for kp in getattr(mod, "knowledge_points", None) or []:
            kp_id = str(getattr(kp, "id", "") or "").strip()
            akc = str(getattr(kp, "atlas_kc_id", "") or "").strip()
            kp_subj = str(getattr(kp, "subject_id", "") or "").strip()
            if mod_id.endswith(".m0") or (prog_subj and kp_subj and kp_subj != prog_subj):
                if kp_id:
                    ext_kcs.add(kp_id)
                if akc:
                    ext_kcs.add(akc)
            if eff_target_kc in {kp_id, akc} or (
                raw_target_kc and raw_target_kc in {kp_id, akc}
            ):
                kp_tier = str(getattr(kp, "tier", "A") or "A").strip().upper()

    if prog_subj and prereq_spec is not None and str(prereq_spec.subject_id or "") != prog_subj:
        ext_kcs.add(eff_target_kc)
        if raw_target_kc:
            ext_kcs.add(raw_target_kc)

    if prereq_spec is not None and getattr(prereq_spec, "tier", None):
        kp_tier = str(prereq_spec.tier).strip().upper()

    return _is_kp_folded_safe(
        progress,
        eff_target_kc,
        kp_tier=kp_tier or "A",
        atlas_kc_id=eff_target_kc,
        ext_kcs=ext_kcs,
    )


def _is_backward_detour_target(
    registry: Any | None,
    progress: Any,
    *,
    parent_kp_id: str,
    weak_kc_id: str = "",
    target_kc_id: str,
) -> bool:
    """Return True iff *target_kc_id* is a valid backward prerequisite of *parent_kp_id*."""
    from collections import deque

    kp_by_id: dict[str, Any] = {}
    kp_pos: dict[str, tuple[int, int]] = {}
    local_prereqs: dict[str, set[str]] = {}
    for mod in getattr(progress, "modules", None) or []:
        m_ord = int(getattr(mod, "order", 0) or 0)
        for idx, kp in enumerate(getattr(mod, "knowledge_points", None) or []):
            kid = str(getattr(kp, "id", "") or "").strip()
            akc = str(getattr(kp, "atlas_kc_id", "") or "").strip()
            if kid:
                kp_by_id[kid] = kp
                kp_pos[kid] = (m_ord, idx)
            if akc:
                kp_by_id.setdefault(akc, kp)
                kp_pos.setdefault(akc, (m_ord, idx))
            prereqs = {
                str(p).strip()
                for p in (
                    list(getattr(kp, "prerequisite_ids", None) or [])
                    + list(getattr(kp, "atlas_prerequisite_ids", None) or [])
                )
                if str(p).strip()
            }
            if kid:
                local_prereqs.setdefault(kid, set()).update(prereqs)
            if akc:
                local_prereqs.setdefault(akc, set()).update(prereqs)

    parent_kp = kp_by_id.get(parent_kp_id)
    if parent_kp is None and parent_kp_id.startswith("diagnosis:"):
        if weak_kc_id:
            parent_ref = weak_kc_id
            parent_kp = kp_by_id.get(weak_kc_id)
        else:
            return True
    else:
        parent_ref = (
            str(getattr(parent_kp, "atlas_kc_id", "") or "").strip() or str(parent_kp.id)
            if parent_kp is not None
            else parent_kp_id
        )

    def _collect_ancestors(start_id: str) -> set[str]:
        ancestors: set[str] = set()
        if not start_id:
            return ancestors
        visited: set[str] = {start_id.casefold()}
        queue: deque[tuple[str, int]] = deque([(start_id, 0)])
        while queue:
            cur, depth = queue.popleft()
            if depth >= 64:
                continue
            next_ids: set[str] = set()
            next_ids.update(local_prereqs.get(cur, ()))
            spec = _lookup_atlas_kc(registry, cur)
            if spec is not None:
                next_ids.update(str(p).strip() for p in (spec.prerequisite_ids or []) if str(p).strip())
            for nid in next_ids:
                ncf = nid.casefold()
                if ncf not in visited:
                    visited.add(ncf)
                    ancestors.add(ncf)
                    nspec = _lookup_atlas_kc(registry, nid)
                    if nspec is not None:
                        ancestors.add(nspec.atlas_kc_id.casefold())
                        for v1 in getattr(nspec, "legacy_v1_kc_ids", None) or []:
                            ancestors.add(str(v1).casefold())
                    queue.append((nid, depth + 1))
        return ancestors

    target_cf = target_kc_id.casefold()
    parent_cf = parent_ref.casefold()
    target_anc = _collect_ancestors(target_kc_id)
    if parent_cf in target_anc or parent_kp_id.casefold() in target_anc:
        return False

    parent_anc = _collect_ancestors(parent_ref)
    if parent_kp_id != parent_ref:
        parent_anc |= _collect_ancestors(parent_kp_id)
    if target_cf in parent_anc:
        return True

    parent_spec = _lookup_atlas_kc(registry, parent_ref)
    target_spec = _lookup_atlas_kc(registry, target_kc_id)
    if parent_spec is not None and target_spec is not None:
        return False

    if parent_kp is not None:
        if target_kc_id in kp_pos and parent_kp.id in kp_pos:
            if kp_pos[target_kc_id] >= kp_pos[parent_kp.id]:
                return False
        if local_prereqs.get(parent_kp.id):
            return False

    prog_subj = str(getattr(progress, "atlas_subject_id", "") or "").strip()
    if prog_subj and target_spec is not None and target_spec.subject_id != prog_subj:
        if registry is not None:
            try:
                ext_ids = {
                    e.atlas_kc_id.casefold()
                    for e in registry.get_external_prereqs(prog_subj, max_hops=4)
                }
                if target_spec.atlas_kc_id.casefold() not in ext_ids:
                    return False
            except Exception:  # noqa: BLE001
                return False
    return True


def _prune_folded_frames_and_rebuild_queue(progress: Any, registry: Any | None) -> None:
    """Prune stale folded detour frames and rebuild `review_queue` excluding folded KCs."""
    kept_frames = []
    for frame in getattr(progress, "detour_stack", None) or []:
        tkc = str(getattr(frame, "target_atlas_kc_id", "") or "").strip()
        tspec = _lookup_atlas_kc(registry, tkc)
        if not _is_detour_target_folded(progress, tkc, tkc, tspec):
            kept_frames.append(frame)
    for idx, frame in enumerate(kept_frames, start=1):
        frame.depth = idx
    progress.detour_stack = kept_frames

    prog_subj = str(getattr(progress, "atlas_subject_id", "") or "").strip()
    kp_lookup: dict[str, Any] = {}
    ext_kcs: set[str] = set()
    for mod in getattr(progress, "modules", None) or []:
        mod_id = str(getattr(mod, "id", "") or "")
        for kp in getattr(mod, "knowledge_points", None) or []:
            kp_id = str(getattr(kp, "id", "") or "").strip()
            akc = str(getattr(kp, "atlas_kc_id", "") or "").strip()
            kp_subj = str(getattr(kp, "subject_id", "") or "").strip()
            if kp_id:
                kp_lookup[kp_id] = kp
            if mod_id.endswith(".m0") or (prog_subj and kp_subj and kp_subj != prog_subj):
                if kp_id:
                    ext_kcs.add(kp_id)
                if akc:
                    ext_kcs.add(akc)

    try:
        from deeptutor.learning.review_strategy import scheduler_for_progress

        sched = scheduler_for_progress(progress)
        rebuilt = sched.build_review_queue(progress)
    except Exception:  # noqa: BLE001
        rebuilt = list(getattr(progress, "review_queue", None) or [])

    progress.review_queue = [
        task
        for task in rebuilt
        if not _is_kp_folded_safe(
            progress,
            str(getattr(task, "knowledge_point_id", "") or "").strip(),
            kp_tier=str(
                getattr(
                    kp_lookup.get(str(getattr(task, "knowledge_point_id", "") or "").strip()),
                    "tier",
                    "A",
                )
                or "A"
            ),
            atlas_kc_id=str(
                getattr(
                    kp_lookup.get(str(getattr(task, "knowledge_point_id", "") or "").strip()),
                    "atlas_kc_id",
                    "",
                )
                or ""
            ),
            ext_kcs=ext_kcs,
        )
    ]


def launch_prereq_detour(
    *,
    subject_id: str,
    prereq_kc_id: str,
    prereq_subject_id: str = "",
    weak_kc_id: str = "",
    trigger_misconception_code: str = "",
    path_id: str = "",
    parent_kp_id: str = "",
    enforce_backward_only: bool | None = None,
    allowed_material_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Patch #23 + Phase 0 Boundaries 5 & 6: Push a depth-1 prerequisite detour onto a matching Mastery Path.

    Handles all boundaries cleanly without mutating `chosen_prog` on rejection:
    - no matching path -> `status="create_required"` with `/learning/mastery/new?...`
    - Boundary 5: target KC folded -> `status="folded_tier_blocked"`
    - Boundary 1: already in `detour_stack` -> `status="already_active"`
    - Boundary 2: stack full (`depth >= 2`) -> `status="stack_full"` with jump URL
    - Boundary 3: acyclicity conflict -> `status="cycle_blocked"`
    - Boundary 6: forward / wrong-track / non-ancestor when `eff_enforce_backward` -> `status="forward_target_blocked"`
    - Boundary 4: user explicitly clicking from diagnosis -> clears prior completed/cooldown gate before push
    """
    from urllib.parse import quote

    from deeptutor.learning.service import MAX_DETOUR_DEPTH, push_detour_frame
    from deeptutor.learning.storage import LearningStore
    from deeptutor.multi_user.learning_access import (
        assigned_reading_material_ids,
        is_learning_path_allowed,
    )
    from deeptutor.services.workspace.context import workspace_url

    target_kc = str(prereq_kc_id or "").strip()
    if not target_kc:
        raise ValueError("prereq_kc_id is required")

    registry = _resolve_atlas_registry()
    prereq_spec = _lookup_atlas_kc(registry, target_kc)
    eff_target_kc = prereq_spec.atlas_kc_id if prereq_spec is not None else target_kc
    eff_prereq_subj = (
        str(prereq_subject_id or "").strip()
        or (prereq_spec.subject_id if prereq_spec is not None else "")
        or str(subject_id or "").strip()
    )
    target_name_zh = prereq_spec.name_zh if prereq_spec is not None else eff_target_kc

    allowed = (
        allowed_material_ids
        if allowed_material_ids is not None
        else assigned_reading_material_ids()
    )
    lstore = LearningStore()

    # Locate candidate Mastery Path
    chosen_prog = None
    explicit_pid = str(path_id or "").strip()
    if explicit_pid and lstore.exists(explicit_pid) and is_learning_path_allowed(
        explicit_pid, allowed, lstore=lstore
    ):
        chosen_prog = lstore.load(explicit_pid)

    if chosen_prog is None:
        all_candidates: list[Any] = []
        for tid in lstore.list_all():
            if not tid or not lstore.exists(tid):
                continue
            if not is_learning_path_allowed(tid, allowed, lstore=lstore):
                continue
            prog = lstore.load(tid)
            if prog is not None:
                all_candidates.append(prog)
        # Prefer path matching prereq_subject_id, then subject_id, then containing weak_kc_id
        for prog in all_candidates:
            if str(getattr(prog, "atlas_subject_id", "") or "").strip() == eff_prereq_subj:
                chosen_prog = prog
                break
        if chosen_prog is None:
            for prog in all_candidates:
                if str(getattr(prog, "atlas_subject_id", "") or "").strip() == str(subject_id or "").strip():
                    chosen_prog = prog
                    break
        if chosen_prog is None and weak_kc_id:
            wk_cf = weak_kc_id.strip().casefold()
            for prog in all_candidates:
                if any(
                    kp.id.casefold() == wk_cf
                    or str(getattr(kp, "atlas_kc_id", "") or "").strip().casefold() == wk_cf
                    for mod in prog.modules
                    for kp in mod.knowledge_points
                ):
                    chosen_prog = prog
                    break

    if chosen_prog is None:
        create_url = (
            f"/learning/mastery/new?atlas_subject={quote(eff_prereq_subj, safe='')}"
            f"&focus_kc={quote(eff_target_kc, safe='')}"
        )
        return {
            "launched": False,
            "status": "create_required",
            "detour_id": "",
            "path_id": "",
            "href": create_url,
            "target_atlas_kc_id": eff_target_kc,
            "target_name_zh": target_name_zh,
        }

    pid = chosen_prog.book_id
    path_href = workspace_url(f"/learning/mastery/{pid}")

    # Resolve parent_kp_id explicitly falling back to active_kp_id / first non-colliding KP
    eff_parent = str(parent_kp_id or "").strip()
    if not eff_parent:
        eff_parent = str(getattr(chosen_prog, "active_kp_id", "") or "").strip()
    if not eff_parent or eff_parent == eff_target_kc or eff_parent.endswith(f":{eff_target_kc}"):
        for mod in chosen_prog.modules:
            for kp in mod.knowledge_points:
                cand = str(kp.id or "").strip()
                if cand and cand != eff_target_kc and not cand.endswith(f":{eff_target_kc}"):
                    eff_parent = cand
                    break
            if eff_parent and eff_parent != eff_target_kc:
                break
    if not eff_parent:
        eff_parent = f"diagnosis:{subject_id}:{weak_kc_id or 'root'}"

    # Boundary 5 (BEFORE Boundary 1): folded tier / explicit folded KC block (zero side effects)
    if _is_detour_target_folded(chosen_prog, eff_target_kc, target_kc, prereq_spec):
        return {
            "launched": False,
            "status": "folded_tier_blocked",
            "detour_id": "",
            "path_id": pid,
            "href": path_href,
            "target_atlas_kc_id": eff_target_kc,
            "target_name_zh": target_name_zh,
        }

    unfolded_frames = [
        f
        for f in chosen_prog.detour_stack
        if not _is_detour_target_folded(
            chosen_prog,
            f.target_atlas_kc_id,
            f.target_atlas_kc_id,
            _lookup_atlas_kc(registry, f.target_atlas_kc_id),
        )
    ]

    # Boundary 1: already active in detour_stack
    for frame in unfolded_frames:
        if frame.target_atlas_kc_id.casefold() == eff_target_kc.casefold():
            return {
                "launched": True,
                "status": "already_active",
                "detour_id": frame.detour_id,
                "path_id": pid,
                "href": path_href,
                "target_atlas_kc_id": frame.target_atlas_kc_id,
                "target_name_zh": frame.target_name_zh or target_name_zh,
            }

    # Boundary 2: stack full (depth >= 2)
    if len(unfolded_frames) >= MAX_DETOUR_DEPTH:
        return {
            "launched": False,
            "status": "stack_full",
            "detour_id": "",
            "path_id": pid,
            "href": path_href,
            "target_atlas_kc_id": eff_target_kc,
            "target_name_zh": target_name_zh,
        }

    # Boundary 3: cycle check
    if eff_target_kc == eff_parent or eff_parent.endswith(f":{eff_target_kc}") or any(
        f.parent_kp_id == eff_target_kc or f.parent_kp_id.endswith(f":{eff_target_kc}")
        for f in unfolded_frames
    ):
        return {
            "launched": False,
            "status": "cycle_blocked",
            "detour_id": "",
            "path_id": pid,
            "href": path_href,
            "target_atlas_kc_id": eff_target_kc,
            "target_name_zh": target_name_zh,
        }

    # Boundary 6 (AFTER Boundary 3, BEFORE Boundary 4): backward-only ancestor/track guard (zero side effects)
    eff_enforce_backward = (
        bool(str(parent_kp_id or "").strip())
        if enforce_backward_only is None
        else bool(enforce_backward_only)
    )
    if eff_enforce_backward and not _is_backward_detour_target(
        registry,
        chosen_prog,
        parent_kp_id=eff_parent,
        weak_kc_id=weak_kc_id,
        target_kc_id=eff_target_kc,
    ):
        return {
            "launched": False,
            "status": "forward_target_blocked",
            "detour_id": "",
            "path_id": pid,
            "href": path_href,
            "target_atlas_kc_id": eff_target_kc,
            "target_name_zh": target_name_zh,
        }

    # Prune any stale folded frames and rebuild review_queue cleanly before mutating/saving
    _prune_folded_frames_and_rebuild_queue(chosen_prog, registry)

    # Boundary 4: Explicit user launch from Subject Diagnosis clears completed/cooldown block
    if eff_target_kc in chosen_prog.completed_detour_kc_ids:
        chosen_prog.completed_detour_kc_ids = [
            k for k in chosen_prog.completed_detour_kc_ids if k != eff_target_kc
        ]
    if eff_target_kc in chosen_prog.detour_deferred_atlas_ids:
        chosen_prog.detour_deferred_atlas_ids.pop(eff_target_kc, None)

    frame = push_detour_frame(
        chosen_prog,
        parent_kp_id=eff_parent,
        target_atlas_kc_id=eff_target_kc,
        target_name_zh=target_name_zh,
        trigger_misconception_code=trigger_misconception_code,
    )
    if frame is None:
        return {
            "launched": False,
            "status": "rejected",
            "detour_id": "",
            "path_id": pid,
            "href": path_href,
            "target_atlas_kc_id": eff_target_kc,
            "target_name_zh": target_name_zh,
        }
    lstore.save(chosen_prog)
    invalidate_review_workbench_cache()
    return {
        "launched": True,
        "status": "pushed",
        "detour_id": frame.detour_id,
        "path_id": pid,
        "href": path_href,
        "target_atlas_kc_id": frame.target_atlas_kc_id,
        "target_name_zh": frame.target_name_zh,
    }


async def launch_prereq_detour_multi(
    *,
    subject_id: str,
    prereq_kc_id: str,
    prereq_subject_id: str = "",
    weak_kc_id: str = "",
    trigger_misconception_code: str = "",
    path_id: str = "",
    parent_kp_id: str = "",
    enforce_backward_only: bool | None = None,
    allowed_material_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Cross-workspace `launch_prereq_detour`: locates the owning per-subject workspace path before launching (Fix 16-2)."""
    from deeptutor.learning.storage import LearningStore
    from deeptutor.multi_user.learning_access import (
        assigned_reading_material_ids,
        is_learning_path_allowed,
    )
    from deeptutor.services.workspace.context import current_workspace_id, workspace_context
    from deeptutor.services.workspace.navigation import read_workspace_indexes

    target_kc = str(prereq_kc_id or "").strip()
    if not target_kc:
        raise ValueError("prereq_kc_id is required")

    registry = _resolve_atlas_registry()
    prereq_spec = _lookup_atlas_kc(registry, target_kc)
    eff_prereq_subj = (
        str(prereq_subject_id or "").strip()
        or (prereq_spec.subject_id if prereq_spec is not None else "")
        or str(subject_id or "").strip()
    )
    allowed = (
        allowed_material_ids
        if allowed_material_ids is not None
        else assigned_reading_material_ids()
    )
    explicit_pid = str(path_id or "").strip()
    wk_cf = str(weak_kc_id or "").strip().casefold()

    async def _probe_workspace() -> list[dict[str, Any]]:
        ws_id = current_workspace_id()
        lstore = LearningStore()
        if explicit_pid and lstore.exists(explicit_pid) and is_learning_path_allowed(
            explicit_pid, allowed, lstore=lstore
        ):
            return [{"priority": -1, "ws_id": ws_id, "path_id": explicit_pid}]

        best_priority: int | None = None
        best_pid = ""
        for tid in lstore.list_all():
            if not tid or not lstore.exists(tid):
                continue
            if not is_learning_path_allowed(tid, allowed, lstore=lstore):
                continue
            prog = lstore.load(tid)
            if prog is None:
                continue
            asubj = str(getattr(prog, "atlas_subject_id", "") or "").strip()
            if asubj == eff_prereq_subj:
                return [{"priority": 0, "ws_id": ws_id, "path_id": tid}]
            if asubj == str(subject_id or "").strip() and (best_priority is None or best_priority > 1):
                best_priority = 1
                best_pid = tid
            elif wk_cf and (best_priority is None or best_priority > 2):
                if any(
                    kp.id.casefold() == wk_cf
                    or str(getattr(kp, "atlas_kc_id", "") or "").strip().casefold() == wk_cf
                    for mod in prog.modules
                    for kp in mod.knowledge_points
                ):
                    best_priority = 2
                    best_pid = tid
        if best_priority is not None:
            return [{"priority": best_priority, "ws_id": ws_id, "path_id": best_pid}]
        return []

    matches, _ = await read_workspace_indexes(_probe_workspace)
    if matches:
        matches.sort(key=lambda m: (int(m["priority"]), str(m.get("ws_id") or "")))
        winner = matches[0]
        with workspace_context(str(winner.get("ws_id") or "")):
            return launch_prereq_detour(
                subject_id=subject_id,
                prereq_kc_id=prereq_kc_id,
                prereq_subject_id=prereq_subject_id,
                weak_kc_id=weak_kc_id,
                trigger_misconception_code=trigger_misconception_code,
                path_id=str(winner.get("path_id") or explicit_pid),
                parent_kp_id=parent_kp_id,
                enforce_backward_only=enforce_backward_only,
                allowed_material_ids=allowed,
            )

    return launch_prereq_detour(
        subject_id=subject_id,
        prereq_kc_id=prereq_kc_id,
        prereq_subject_id=prereq_subject_id,
        weak_kc_id=weak_kc_id,
        trigger_misconception_code=trigger_misconception_code,
        path_id=explicit_pid,
        parent_kp_id=parent_kp_id,
        enforce_backward_only=enforce_backward_only,
        allowed_material_ids=allowed,
    )


def _fetch_history_rows_single_db(
    db_path: Path,
    *,
    scope: PracticeScopeFilter,
    verdict: str = "all",
    source: str = "all",
    date_from: float | None = None,
    date_to: float | None = None,
    has_handwriting: bool | None = None,
    search: str = "",
    session_run_id: str = "",
    include_undone: bool = False,
    limit: int = 30,
    cursor_ts: float | None = None,
    cursor_key: str | None = None,
    content_workspace_id: str = "",
    content_workspace_name: str = "",
    language: str = "zh",
    allowed_material_ids: set[str] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Fetch up to `limit + 1` deduplicated attempt history rows + session_run headers from one DB."""
    if not db_path.exists():
        return [], {}
    from deeptutor.multi_user.learning_access import (
        assigned_reading_material_ids,
        notebook_entry_acl_sql,
    )

    allowed = (
        allowed_material_ids
        if allowed_material_ids is not None
        else assigned_reading_material_ids()
    )
    registry = _resolve_atlas_registry()
    fetch_cap = max(1, min(int(limit), 100)) + 1

    with open_sqlite(db_path, timeout=8) as conn:
        conn.row_factory = sqlite3.Row
        has_nb = bool(
            conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
            ).fetchone()
        )
        has_ev = bool(
            conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_review_events'"
            ).fetchone()
        )
        has_cel = bool(
            conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='cognitive_evidence_log'"
            ).fetchone()
        )
        if not has_nb and not has_cel:
            return [], {}

        has_aa = bool(
            conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='assessment_attempts'"
            ).fetchone()
        )
        has_ap = bool(
            conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_appeals'"
            ).fetchone()
        )

        clean_run = str(session_run_id or "").strip()
        clean_search = str(search or "").strip()
        clean_verdict = str(verdict or "all").strip().lower()
        clean_source = str(source or "all").strip().lower()

        rows_a: list[dict[str, Any]] = []
        rows_b: list[dict[str, Any]] = []

        if has_nb:
            _initialize_practice_cached(conn, db_path)
            acl_sql, acl_params = notebook_entry_acl_sql(allowed, alias="n")
            paper_guard = exclude_paper_fsrs_entry_sql(conn, alias="n")
            scope_sql, scope_params = build_taxonomy_scope_sql(conn, scope, alias="n")
            nb_cols = {
                str(r[1])
                for r in conn.execute("PRAGMA table_info(notebook_entries)").fetchall()
            }
            has_tax = {"grade_band", "subject_id", "module_id"} <= nb_cols
            tax_cols_sql = (
                "COALESCE(n.grade_band, '') AS grade_band, "
                "COALESCE(n.subject_id, '') AS subject_id, "
                "COALESCE(n.module_id, '') AS module_id,"
                if has_tax
                else "'' AS grade_band, '' AS subject_id, '' AS module_id,"
            )
            aa_join = (
                "LEFT JOIN assessment_attempts aa ON e.request_id LIKE 'assess:%' AND aa.attempt_id = substr(e.request_id, 8)"
                if has_aa
                else ""
            )
            aa_source_expr = (
                "COALESCE(NULLIF(aa.source, ''), NULLIF(n.source, ''), 'practice')"
                if has_aa
                else "COALESCE(NULLIF(n.source, ''), 'practice')"
            )
            ap_join = (
                "LEFT JOIN practice_appeals ap ON ap.review_request_id = e.request_id AND ap.status = 'open'"
                if has_ap
                else ""
            )
            ap_expr = "CASE WHEN ap.id IS NOT NULL THEN 1 ELSE 0 END" if has_ap else "0"

            if has_ev:
                track_a_conds = [
                    "(n.session_id IS NULL OR s.deleted_at IS NULL)",
                    paper_guard,
                ]
                track_a_params: list[Any] = []
                if not include_undone:
                    track_a_conds.append("e.undone_at IS NULL")
                if scope_sql:
                    track_a_conds.append(scope_sql.lstrip(" AND "))
                    track_a_params.extend(scope_params)
                if acl_sql:
                    track_a_conds.append(acl_sql.lstrip(" AND "))
                    track_a_params.extend(acl_params)
                if date_from is not None:
                    track_a_conds.append("e.reviewed_at >= ?")
                    track_a_params.append(float(date_from))
                if date_to is not None:
                    track_a_conds.append("e.reviewed_at <= ?")
                    track_a_params.append(float(date_to))
                if clean_run:
                    track_a_conds.append("e.session_run_id = ?")
                    track_a_params.append(clean_run)
                if clean_search:
                    escaped = clean_search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                    like = f"%{escaped}%"
                    track_a_conds.append(
                        "(n.question LIKE ? ESCAPE '\\' OR e.answer LIKE ? ESCAPE '\\' OR n.knowledge_point_id LIKE ? ESCAPE '\\')"
                    )
                    track_a_params.extend([like, like, like])
                if has_handwriting is True:
                    track_a_conds.append(
                        "(COALESCE(art.scratchpad_images_json, '[]') NOT IN ('', '[]') "
                        "OR json_extract(e.outcome_json, '$.grading_mode') IN ('multimodal_rubric', 'multimodal_rubric_strict'))"
                    )
                elif has_handwriting is False:
                    track_a_conds.append(
                        "COALESCE(art.scratchpad_images_json, '[]') IN ('', '[]') "
                        "AND COALESCE(json_extract(e.outcome_json, '$.grading_mode'), '') NOT IN ('multimodal_rubric', 'multimodal_rubric_strict')"
                    )

                if clean_verdict == "cram":
                    track_a_conds.append(
                        "(COALESCE(e.is_cram, 0) = 1 OR json_extract(e.outcome_json, '$.cram_only') = 1)"
                    )
                elif clean_verdict == "appealed":
                    if has_ap:
                        track_a_conds.append("ap.id IS NOT NULL")
                    else:
                        track_a_conds.append("0")
                elif clean_verdict == "revealed":
                    track_a_conds.append("e.answer_revealed = 1")
                elif clean_verdict == "hinted":
                    track_a_conds.append("e.answer_revealed = 0 AND COALESCE(e.hint_level_used, 0) > 0")
                elif clean_verdict == "wrong":
                    track_a_conds.append(
                        "(json_extract(e.outcome_json, '$.correct') = 0 OR e.rating = 'again')"
                    )
                elif clean_verdict == "independent":
                    track_a_conds.append(
                        "COALESCE(e.is_cram, 0) = 0 AND e.answer_revealed = 0 AND COALESCE(e.hint_level_used, 0) = 0 "
                        "AND COALESCE(json_extract(e.outcome_json, '$.self_report'), 0) = 0 "
                        "AND (json_extract(e.outcome_json, '$.correct') = 1 OR e.rating IN ('good', 'easy', 'hard'))"
                    )

                if clean_source and clean_source != "all":
                    track_a_conds.append(f"lower({aa_source_expr}) = ?")
                    track_a_params.append(clean_source)

                if cursor_ts is not None and cursor_key is not None:
                    track_a_conds.append(
                        "(e.reviewed_at < ? OR (e.reviewed_at = ? AND ('ev:' || e.request_id) > ?))"
                    )
                    track_a_params.extend([float(cursor_ts), float(cursor_ts), str(cursor_key)])

                track_a_sql = f"""
                    SELECT
                        ('ev:' || e.request_id) AS attempt_key,
                        e.entry_id,
                        e.request_id,
                        COALESCE(e.session_run_id, '') AS session_run_id,
                        e.reviewed_at AS occurred_at,
                        n.question,
                        e.answer AS user_answer,
                        e.rating,
                        e.outcome_json,
                        COALESCE(e.hint_level_used, 0) AS hint_level_used,
                        COALESCE(e.answer_revealed, 0) AS answer_revealed,
                        COALESCE(e.is_cram, 0) AS is_cram,
                        e.response_time_ms,
                        e.undone_at,
                        n.knowledge_point_id,
                        n.section_title,
                        {tax_cols_sql}
                        {aa_source_expr} AS eff_source,
                        {ap_expr} AS has_open_appeal,
                        COALESCE(NULLIF(e.misconception_code, ''), NULLIF(art.misconception_code, ''), '') AS eff_mc_code,
                        COALESCE(art.artifact_id, '') AS artifact_id,
                        COALESCE(art.grading_mode, '') AS art_grading_mode,
                        COALESCE(art.scratchpad_images_json, '[]') AS art_images_json,
                        COALESCE(art.step_verdicts_json, '[]') AS art_steps_json
                    FROM practice_review_events e
                    JOIN notebook_entries n ON n.id = e.entry_id
                    LEFT JOIN sessions s ON s.id = n.session_id
                    LEFT JOIN practice_attempt_artifacts art ON art.artifact_id = e.artifact_id AND e.artifact_id != ''
                    {aa_join}
                    {ap_join}
                    WHERE {' AND '.join(track_a_conds)}
                    ORDER BY e.reviewed_at DESC, attempt_key ASC
                    LIMIT ?
                """
                rows_a = [
                    dict(r) for r in conn.execute(track_a_sql, [*track_a_params, fetch_cap]).fetchall()
                ]

            # Track B: Unmirrored assessment_attempts (legacy / ungraded / deferred)
            include_track_b = (
                has_aa
                and not clean_run
                and clean_verdict in {"all", "wrong", "independent"}
                and has_handwriting is not True
            )
            if include_track_b:
                track_b_conds = [
                    "a.notebook_entry_id IS NOT NULL",
                    "(n.session_id IS NULL OR s.deleted_at IS NULL)",
                    paper_guard,
                ]
                if has_ev:
                    track_b_conds.append(
                        "NOT EXISTS (SELECT 1 FROM practice_review_events pre WHERE pre.request_id = ('assess:' || a.attempt_id))"
                    )
                track_b_params: list[Any] = []
                if scope_sql:
                    track_b_conds.append(scope_sql.lstrip(" AND "))
                    track_b_params.extend(scope_params)
                if acl_sql:
                    track_b_conds.append(acl_sql.lstrip(" AND "))
                    track_b_params.extend(acl_params)
                if date_from is not None:
                    track_b_conds.append("a.occurred_at >= ?")
                    track_b_params.append(float(date_from))
                if date_to is not None:
                    track_b_conds.append("a.occurred_at <= ?")
                    track_b_params.append(float(date_to))
                if clean_search:
                    escaped = clean_search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                    like = f"%{escaped}%"
                    track_b_conds.append(
                        "(n.question LIKE ? ESCAPE '\\' OR a.assessment_json LIKE ? ESCAPE '\\' OR n.knowledge_point_id LIKE ? ESCAPE '\\')"
                    )
                    track_b_params.extend([like, like, like])
                if clean_verdict == "wrong":
                    track_b_conds.append("a.result IN ('incorrect', 'partial')")
                elif clean_verdict == "independent":
                    track_b_conds.append("a.result = 'correct'")
                if clean_source and clean_source != "all":
                    track_b_conds.append("lower(COALESCE(NULLIF(a.source, ''), NULLIF(n.source, ''), 'practice')) = ?")
                    track_b_params.append(clean_source)
                if cursor_ts is not None and cursor_key is not None:
                    track_b_conds.append(
                        "(a.occurred_at < ? OR (a.occurred_at = ? AND ('assess:' || a.attempt_id) > ?))"
                    )
                    track_b_params.extend([float(cursor_ts), float(cursor_ts), str(cursor_key)])

                track_b_sql = f"""
                    SELECT
                        ('assess:' || a.attempt_id) AS attempt_key,
                        a.notebook_entry_id AS entry_id,
                        '' AS request_id,
                        '' AS session_run_id,
                        a.occurred_at AS occurred_at,
                        n.question,
                        '' AS user_answer,
                        CASE WHEN a.result = 'correct' THEN 'good' WHEN a.result IN ('incorrect', 'partial') THEN 'again' ELSE '' END AS rating,
                        '{{}}' AS outcome_json,
                        0 AS hint_level_used,
                        0 AS answer_revealed,
                        0 AS is_cram,
                        NULL AS response_time_ms,
                        NULL AS undone_at,
                        n.knowledge_point_id,
                        n.section_title,
                        {tax_cols_sql}
                        COALESCE(NULLIF(a.source, ''), NULLIF(n.source, ''), 'practice') AS eff_source,
                        0 AS has_open_appeal,
                        '' AS eff_mc_code,
                        '' AS artifact_id,
                        COALESCE(a.assessment_type, '') AS art_grading_mode,
                        '[]' AS art_images_json,
                        '[]' AS art_steps_json,
                        a.result AS aa_result,
                        a.assessment_json AS aa_assessment_json
                    FROM assessment_attempts a
                    JOIN notebook_entries n ON n.id = a.notebook_entry_id
                    LEFT JOIN sessions s ON s.id = n.session_id
                    WHERE {' AND '.join(track_b_conds)}
                    ORDER BY a.occurred_at DESC, attempt_key ASC
                    LIMIT ?
                """
                rows_b = [
                    dict(r)
                    for r in conn.execute(track_b_sql, [*track_b_params, fetch_cap]).fetchall()
                ]

        # Track C: Standalone cognitive_evidence_log rows (placement / KST / step_scaffold / mastery_path)
        rows_c: list[dict[str, Any]] = []
        alias_to_canonical: dict[str, str] = {}
        display_names: dict[str, str] = {}
        include_track_c = (
            has_cel
            and not clean_run
            and clean_verdict in {"all", "independent", "wrong", "hinted", "revealed"}
            and has_handwriting is not True
        )
        if include_track_c:
            from deeptutor.services.cognition.identity import scope_keys

            c_user, c_ws = scope_keys(None, None)
            alias_to_canonical, display_names = _load_kc_resolution_maps(
                conn, registry, target_subject_id=scope.normalized().subject_id
            )
            eff_scope = scope.normalized()
            kc_by_id_cf = (
                _build_subject_kc_cf_map(registry, eff_scope.subject_id)
                if eff_scope.subject_id and hasattr(registry, "_subject_dirs")
                else _get_kc_by_id_cf(registry)
            )
            has_ck = bool(
                conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='cognitive_kcs'"
                ).fetchone()
            )

            track_c_conds = [
                "cel.user_id = ?",
                "cel.workspace_id = ?",
                "cel.event_kind NOT IN ('undo_reversal', 'fire_credit', 'learner_override')",
                "cel.grading_tier != 'self_report'",
                "cel.evidence_weight > 0",
                "lower(cel.kc_id) NOT LIKE 'paper:%'",
            ]
            track_c_params: list[Any] = [c_user, c_ws]
            if not include_undone:
                track_c_conds.append("cel.voided_at IS NULL")
            if has_ev:
                track_c_conds.append(
                    "NOT EXISTS ("
                    "SELECT 1 FROM practice_review_events pre "
                    "WHERE pre.undone_at IS NULL "
                    "AND ("
                    "(cel.source_ref_id != '' AND (pre.request_id = cel.source_ref_id OR pre.request_id = ('assess:' || cel.source_ref_id))) "
                    "OR (cel.entry_id IS NOT NULL AND pre.entry_id = cel.entry_id AND ABS(pre.reviewed_at - cel.observed_at) <= 1.0)"
                    ")"
                    ")"
                )
            if has_aa:
                track_c_conds.append(
                    "NOT EXISTS ("
                    "SELECT 1 FROM assessment_attempts aa2 "
                    "WHERE cel.source_ref_id != '' AND aa2.attempt_id = cel.source_ref_id"
                    ")"
                )
            if allowed is not None:
                if not allowed:
                    track_c_conds.append("0")
                else:
                    al_sorted = sorted(allowed)
                    ph_al = ",".join("?" for _ in al_sorted)
                    track_c_conds.append(f"(cel.material_id = '' OR cel.material_id IN ({ph_al}))")
                    track_c_params.extend(al_sorted)
            if eff_scope.material_id:
                track_c_conds.append("cel.material_id = ?")
                track_c_params.append(eff_scope.material_id)
            if eff_scope.course_id:
                track_c_conds.append("cel.path_id = ?")
                track_c_params.append(eff_scope.course_id)
            if eff_scope.misconception_code:
                track_c_conds.append("cel.misconception_code = ?")
                track_c_params.append(eff_scope.misconception_code)
            if eff_scope.subject_id.startswith("course:"):
                track_c_conds.append("cel.path_id = ?")
                track_c_params.append(eff_scope.subject_id[7:])
            elif eff_scope.subject_id.startswith("material:"):
                track_c_conds.append("cel.material_id = ?")
                track_c_params.append(eff_scope.subject_id[9:])
            elif eff_scope.grade_band == "custom" and not eff_scope.subject_id:
                track_c_conds.append("0")
            elif eff_scope.grade_band or eff_scope.subject_id or eff_scope.module_id or eff_scope.kc_id:
                if eff_scope.grade_band == "custom":
                    track_c_conds.append("0")
                else:
                    matching_canon_cf: set[str] = set()
                    for kcf, spec in kc_by_id_cf.items():
                        if eff_scope.grade_band and spec.grade_band != eff_scope.grade_band:
                            continue
                        if eff_scope.subject_id and spec.subject_id != eff_scope.subject_id:
                            continue
                        if eff_scope.module_id and spec.module_id != eff_scope.module_id:
                            continue
                        if eff_scope.kc_id and kcf != eff_scope.kc_id.casefold():
                            continue
                        matching_canon_cf.add(kcf)
                    if eff_scope.kc_id:
                        matching_canon_cf.add(eff_scope.kc_id.casefold())
                    matching_all_cf = set(matching_canon_cf)
                    for alias_cf, canon_val in alias_to_canonical.items():
                        if canon_val.casefold() in matching_canon_cf:
                            matching_all_cf.add(alias_cf)
                    kc_or_parts: list[str] = []
                    if matching_all_cf:
                        sorted_kcs = sorted(matching_all_cf)
                        ph_kcs = ",".join("?" for _ in sorted_kcs)
                        kc_or_parts.append(f"lower(cel.kc_id) IN ({ph_kcs})")
                        track_c_params.extend(sorted_kcs)
                    if has_ck and eff_scope.subject_id and not eff_scope.module_id and not eff_scope.kc_id:
                        kc_or_parts.append(
                            "EXISTS (SELECT 1 FROM cognitive_kcs ck WHERE ck.kc_id = cel.kc_id AND ck.domain_tag = ?)"
                        )
                        track_c_params.append(f"stem_atlas:{eff_scope.subject_id}")
                    if kc_or_parts:
                        track_c_conds.append("(" + " OR ".join(kc_or_parts) + ")")
                    else:
                        track_c_conds.append("0")

            if date_from is not None:
                track_c_conds.append("cel.observed_at >= ?")
                track_c_params.append(float(date_from))
            if date_to is not None:
                track_c_conds.append("cel.observed_at <= ?")
                track_c_params.append(float(date_to))
            if clean_verdict == "wrong":
                track_c_conds.append("cel.is_correct = 0")
            elif clean_verdict == "independent":
                track_c_conds.append(
                    "COALESCE(cel.answer_revealed, 0) = 0 AND COALESCE(cel.hint_level, 0) = 0 AND cel.is_correct = 1"
                )
            elif clean_verdict == "hinted":
                track_c_conds.append(
                    "COALESCE(cel.answer_revealed, 0) = 0 AND COALESCE(cel.hint_level, 0) > 0"
                )
            elif clean_verdict == "revealed":
                track_c_conds.append("COALESCE(cel.answer_revealed, 0) = 1")
            if clean_source and clean_source != "all":
                track_c_conds.append(
                    "lower(COALESCE(NULLIF(cel.source_brain, ''), 'mastery_path')) = ?"
                )
                track_c_params.append(clean_source)
            if clean_search:
                escaped = clean_search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                like = f"%{escaped}%"
                if has_nb:
                    track_c_conds.append(
                        "(cel.kc_id LIKE ? ESCAPE '\\' OR cel.payload_json LIKE ? ESCAPE '\\' OR COALESCE(n.question, '') LIKE ? ESCAPE '\\')"
                    )
                    track_c_params.extend([like, like, like])
                else:
                    track_c_conds.append(
                        "(cel.kc_id LIKE ? ESCAPE '\\' OR cel.payload_json LIKE ? ESCAPE '\\')"
                    )
                    track_c_params.extend([like, like])
            if cursor_ts is not None and cursor_key is not None:
                track_c_conds.append(
                    "(cel.observed_at < ? OR (cel.observed_at = ? AND ('cel:' || cel.event_id) > ?))"
                )
                track_c_params.extend([float(cursor_ts), float(cursor_ts), str(cursor_key)])

            nb_join_c = "LEFT JOIN notebook_entries n ON n.id = cel.entry_id" if has_nb else ""
            q_expr_c = "COALESCE(n.question, '')" if has_nb else "''"
            sec_expr_c = "COALESCE(n.section_title, '')" if has_nb else "''"
            track_c_sql = f"""
                SELECT
                    ('cel:' || cel.event_id) AS attempt_key,
                    cel.entry_id AS entry_id,
                    COALESCE(cel.source_ref_id, '') AS request_id,
                    '' AS session_run_id,
                    cel.observed_at AS occurred_at,
                    {q_expr_c} AS question,
                    '' AS user_answer,
                    CASE WHEN cel.is_correct = 1 THEN 'good' WHEN cel.is_correct = 0 THEN 'again' ELSE '' END AS rating,
                    '{{}}' AS outcome_json,
                    COALESCE(cel.hint_level, 0) AS hint_level_used,
                    COALESCE(cel.answer_revealed, 0) AS answer_revealed,
                    0 AS is_cram,
                    cel.response_ms AS response_time_ms,
                    cel.voided_at AS undone_at,
                    cel.kc_id AS knowledge_point_id,
                    {sec_expr_c} AS section_title,
                    '' AS grade_band,
                    '' AS subject_id,
                    '' AS module_id,
                    COALESCE(NULLIF(cel.source_brain, ''), 'mastery_path') AS eff_source,
                    0 AS has_open_appeal,
                    COALESCE(cel.misconception_code, '') AS eff_mc_code,
                    '' AS artifact_id,
                    COALESCE(cel.grading_tier, '') AS art_grading_mode,
                    '[]' AS art_images_json,
                    '[]' AS art_steps_json,
                    1 AS is_cel_row,
                    cel.is_correct AS cel_is_correct,
                    COALESCE(cel.payload_json, '{{}}') AS cel_payload_json
                FROM cognitive_evidence_log cel
                {nb_join_c}
                WHERE {' AND '.join(track_c_conds)}
                ORDER BY cel.observed_at DESC, attempt_key ASC
                LIMIT ?
            """
            rows_c = [
                dict(r)
                for r in conn.execute(track_c_sql, [*track_c_params, fetch_cap]).fetchall()
            ]

    merged_raw = sorted(
        [*rows_a, *rows_b, *rows_c],
        key=lambda r: (-float(r["occurred_at"] or 0.0), str(r["attempt_key"])),
    )[:fetch_cap]

    items: list[dict[str, Any]] = []
    session_runs: dict[str, dict[str, Any]] = {}
    mod_map = _build_atlas_module_map(registry)
    for raw in merged_raw:
        out = _safe_json_loads(raw.get("outcome_json"), {})
        aa_meta = (
            _safe_json_loads(raw.get("aa_assessment_json"), {})
            if "aa_assessment_json" in raw
            else {}
        )
        cel_payload = (
            _safe_json_loads(raw.get("cel_payload_json"), {})
            if raw.get("is_cel_row")
            else {}
        )
        is_cram = bool(raw.get("is_cram") or out.get("cram_only"))
        hint_lvl = int(raw.get("hint_level_used") or aa_meta.get("hints_used") or 0)
        revealed = bool(raw.get("answer_revealed") or aa_meta.get("answer_revealed"))
        self_rep = bool(out.get("self_report"))
        has_appeal = bool(raw.get("has_open_appeal"))
        rating = str(raw.get("rating") or "")
        if raw.get("is_cel_row"):
            cel_c = raw.get("cel_is_correct")
            is_corr = True if cel_c == 1 else (False if cel_c == 0 else None)
        elif "aa_result" in raw:
            ares = str(raw.get("aa_result") or "").lower()
            is_corr = (
                True if ares == "correct" else (False if ares in {"incorrect", "partial"} else None)
            )
        else:
            is_corr = out.get("correct") if out.get("correct") in (True, False) else None
        user_ans_raw = str(
            raw.get("user_answer")
            or aa_meta.get("user_answer")
            or aa_meta.get("student_answer")
            or aa_meta.get("answer")
            or cel_payload.get("user_answer")
            or cel_payload.get("answer")
            or ""
        )
        rt_ms = raw.get("response_time_ms")
        if rt_ms is None and aa_meta.get("response_time") is not None:
            try:
                rt_ms = int(float(aa_meta["response_time"]) * 1000)
            except (TypeError, ValueError):
                rt_ms = None
        badge = _derive_verdict_badge(
            is_cram=is_cram,
            is_correct=is_corr,
            hint_level_used=hint_lvl,
            answer_revealed=revealed,
            self_report=self_rep,
            has_open_appeal=has_appeal,
            rating=rating,
        )
        raw_kid = str(raw.get("knowledge_point_id") or "") or str(raw.get("section_title") or "")
        kid = alias_to_canonical.get(raw_kid.casefold(), raw_kid) if raw.get("is_cel_row") else raw_kid
        gb = str(raw.get("grade_band") or "")
        sid = str(raw.get("subject_id") or "")
        mid = str(raw.get("module_id") or "")
        kc_spec = _lookup_atlas_kc(registry, kid) if registry is not None else None
        if kc_spec is not None:
            kid = kc_spec.atlas_kc_id
            gb = gb or kc_spec.grade_band
            sid = sid or kc_spec.subject_id
            mid = mid or kc_spec.module_id
        subj_name = sid
        mod_name = mid
        kc_label = display_names.get(raw_kid.casefold()) or display_names.get(kid.casefold()) or kid
        if registry is not None:
            if sid in STEM_SUBJECT_GRADE_BAND:
                subj_obj = _lookup_atlas_subject(registry, sid)
                if subj_obj is not None:
                    subj_name = subj_obj.name_zh
            if mid and mid in mod_map:
                mod_name = mod_map[mid].name_zh
            if kc_spec is not None:
                kc_label = kc_spec.name_zh
        q_preview_raw = str(
            raw.get("question")
            or cel_payload.get("question")
            or cel_payload.get("stem")
            or cel_payload.get("prompt")
            or (kc_label if raw.get("is_cel_row") else "")
            or ""
        )
        mc_code = str(raw.get("eff_mc_code") or "").strip()
        mc_tag, _, _ = _lookup_misconception_meta(mc_code, language=language)
        imgs = _safe_json_loads(raw.get("art_images_json"), [])
        steps = _safe_json_loads(raw.get("art_steps_json"), [])
        has_hw = bool(imgs) or str(raw.get("art_grading_mode") or "") in {
            "multimodal_rubric",
            "multimodal_rubric_strict",
        }
        has_step_audit = bool(steps)

        item = {
            "attempt_key": str(raw["attempt_key"]),
            "entry_id": int(raw["entry_id"]) if raw.get("entry_id") is not None else None,
            "request_id": str(raw.get("request_id") or ""),
            "session_run_id": str(raw.get("session_run_id") or ""),
            "occurred_at": float(raw["occurred_at"] or 0.0),
            "grade_band": gb,
            "subject_id": sid,
            "subject_name": subj_name,
            "module_id": mid,
            "module_name": mod_name,
            "kc_id": kid,
            "kc_label": kc_label,
            "question_preview": q_preview_raw[:140],
            "user_answer_preview": user_ans_raw[:120],
            "verdict_badge": badge,
            "rating": rating,
            "is_correct": is_corr,
            "hint_level_used": hint_lvl,
            "answer_revealed": revealed,
            "is_cram": is_cram,
            "has_open_appeal": has_appeal,
            "misconception_code": mc_code,
            "misconception_tag": mc_tag,
            "response_time_ms": rt_ms,
            "source": str(raw.get("eff_source") or "practice"),
            "has_handwriting": has_hw,
            "has_step_audit": has_step_audit,
            "artifact_id": str(raw.get("artifact_id") or ""),
            "undone": raw.get("undone_at") is not None,
            "content_workspace_id": content_workspace_id,
            "content_workspace_name": content_workspace_name,
        }
        items.append(item)

        run_id = item["session_run_id"]
        if run_id:
            rh = session_runs.setdefault(
                run_id,
                {
                    "session_run_id": run_id,
                    "started_at": item["occurred_at"],
                    "ended_at": item["occurred_at"],
                    "attempt_count": 0,
                    "correct_count": 0,
                    "wrong_count": 0,
                    "is_cram": item["is_cram"],
                    "total_time_ms": 0,
                    "subject_ids": [],
                    "mistake_entry_ids": [],
                },
            )
            rh["started_at"] = min(rh["started_at"], item["occurred_at"])
            rh["ended_at"] = max(rh["ended_at"], item["occurred_at"])
            rh["attempt_count"] += 1
            if item["is_correct"] is True:
                rh["correct_count"] += 1
            elif item["is_correct"] is False or item["rating"] == "again":
                rh["wrong_count"] += 1
                if item["entry_id"] is not None and item["entry_id"] not in rh["mistake_entry_ids"]:
                    rh["mistake_entry_ids"].append(item["entry_id"])
            if item["response_time_ms"] is not None:
                rh["total_time_ms"] += int(item["response_time_ms"])
            if sid and sid not in rh["subject_ids"]:
                rh["subject_ids"].append(sid)

    return items, session_runs


def list_attempt_history(
    db_path: Path,
    *,
    scope: PracticeScopeFilter | None = None,
    verdict: str = "all",
    source: str = "all",
    date_from: float | None = None,
    date_to: float | None = None,
    has_handwriting: bool | None = None,
    search: str = "",
    session_run_id: str = "",
    include_undone: bool = False,
    group_by: str = "timeline",
    cursor: str | None = None,
    limit: int = 30,
    language: str = "zh",
    allowed_material_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Single-workspace paginated attempt history with keyset cursor & 3-table dedup."""
    eff_limit = max(1, min(int(limit or 30), 100))
    eff_scope = (scope or PracticeScopeFilter()).normalized()
    decoded = _decode_cursor(cursor)
    c_ts = float(decoded["ts"]) if (decoded and decoded.get("ts") is not None) else None
    c_key = str(decoded["key"]) if (decoded and decoded.get("key") is not None) else None

    rows, runs = _fetch_history_rows_single_db(
        db_path,
        scope=eff_scope,
        verdict=verdict,
        source=source,
        date_from=date_from,
        date_to=date_to,
        has_handwriting=has_handwriting,
        search=search,
        session_run_id=session_run_id,
        include_undone=include_undone,
        limit=eff_limit,
        cursor_ts=c_ts,
        cursor_key=c_key,
        language=language,
        allowed_material_ids=allowed_material_ids,
    )
    has_more = len(rows) > eff_limit
    page_items = rows[:eff_limit]
    next_cursor = None
    if has_more and page_items:
        last = page_items[-1]
        next_cursor = _encode_cursor(
            {"mode": "single", "ts": last["occurred_at"], "key": last["attempt_key"]}
        )
    run_list = sorted(runs.values(), key=lambda r: -float(r["ended_at"]))
    return {
        "group_by": "session_run" if group_by == "session_run" else "timeline",
        "items": page_items,
        "session_runs": run_list,
        "next_cursor": next_cursor,
        "has_more": has_more,
        "unavailable_workspaces": [],
    }


async def list_attempt_history_multi(
    *,
    scope: PracticeScopeFilter | None = None,
    verdict: str = "all",
    source: str = "all",
    date_from: float | None = None,
    date_to: float | None = None,
    has_handwriting: bool | None = None,
    search: str = "",
    session_run_id: str = "",
    include_undone: bool = False,
    group_by: str = "timeline",
    cursor: str | None = None,
    limit: int = 30,
    language: str = "zh",
) -> dict[str, Any]:
    """Multi-workspace K-way merge history query with composite total-order cursor (L18)."""
    from deeptutor.services.session import get_sqlite_session_store
    from deeptutor.services.workspace.context import current_workspace_id
    from deeptutor.services.workspace.navigation import read_workspace_indexes

    eff_limit = max(1, min(int(limit or 30), 100))
    eff_scope = (scope or PracticeScopeFilter()).normalized()
    decoded = _decode_cursor(cursor)
    c_ts = float(decoded["ts"]) if (decoded and decoded.get("ts") is not None) else None
    c_ws = str(decoded.get("ws") or "") if decoded else ""
    c_key = str(decoded.get("key") or "") if decoded else ""

    run_headers: list[dict[str, Any]] = []

    async def _read_one() -> list[dict[str, Any]]:
        ws_id = current_workspace_id()
        db_path = get_sqlite_session_store().db_path
        # Derive per-workspace keyset anchor respecting total order (-occurred_at, ws_id, attempt_key)
        ws_cursor_ts = c_ts
        ws_cursor_key: str | None = None
        if c_ts is not None:
            if ws_id > c_ws:
                ws_cursor_key = ""  # same ts with higher ws_id is strictly after (c_ts, c_ws, c_key)
            elif ws_id == c_ws:
                ws_cursor_key = c_key
            else:
                ws_cursor_ts = c_ts
                ws_cursor_key = "\uffff"  # force e.reviewed_at < c_ts
        rows, runs = await asyncio.to_thread(
            _fetch_history_rows_single_db,
            Path(db_path),
            scope=eff_scope,
            verdict=verdict,
            source=source,
            date_from=date_from,
            date_to=date_to,
            has_handwriting=has_handwriting,
            search=search,
            session_run_id=session_run_id,
            include_undone=include_undone,
            limit=eff_limit,
            cursor_ts=ws_cursor_ts,
            cursor_key=ws_cursor_key,
            content_workspace_id=ws_id,
            language=language,
        )
        run_headers.extend(
            {**rh, "content_workspace_id": ws_id} for rh in runs.values()
        )
        return rows

    all_rows, unavailable = await read_workspace_indexes(_read_one)
    # Apply strict composite total-order filter across workspaces
    if c_ts is not None:
        anchor = (-c_ts, c_ws, c_key)
        all_rows = [
            r
            for r in all_rows
            if (-float(r["occurred_at"] or 0.0), str(r.get("content_workspace_id") or ""), str(r["attempt_key"]))
            > anchor
        ]
    all_rows.sort(
        key=lambda r: (
            -float(r["occurred_at"] or 0.0),
            str(r.get("content_workspace_id") or ""),
            str(r["attempt_key"]),
        )
    )
    has_more = len(all_rows) > eff_limit
    page_items = all_rows[:eff_limit]
    next_cursor = None
    if has_more and page_items:
        last = page_items[-1]
        next_cursor = _encode_cursor(
            {
                "mode": "multi",
                "ts": last["occurred_at"],
                "ws": str(last.get("content_workspace_id") or ""),
                "key": last["attempt_key"],
            }
        )
    run_headers.sort(key=lambda r: -float(r["ended_at"]))
    return {
        "group_by": "session_run" if group_by == "session_run" else "timeline",
        "items": page_items,
        "session_runs": run_headers,
        "next_cursor": next_cursor,
        "has_more": has_more,
        "unavailable_workspaces": unavailable,
    }


def get_question_attempt_archive(
    db_path: Path,
    *,
    entry_id: int,
    language: str = "zh",
    now: float | None = None,
) -> dict[str, Any]:
    """Per-question full lifecycle archive (entry + FSRS/FIRe state + attempts 1..N + transfer)."""
    moment = time.time() if now is None else float(now)
    registry = _resolve_atlas_registry()

    with open_sqlite(db_path, timeout=8) as conn:
        conn.row_factory = sqlite3.Row
        _initialize_practice_cached(conn, db_path)
        row = conn.execute(
            """
            SELECT n.*, COALESCE(s.title, '') AS session_title
            FROM notebook_entries n
            LEFT JOIN sessions s ON s.id = n.session_id
            WHERE n.id = ? AND (n.session_id IS NULL OR s.deleted_at IS NULL)
            """,
            (int(entry_id),),
        ).fetchone()
        if row is None:
            raise LookupError("Question not found")
        erow = dict(row)
        opts = _safe_json_loads(erow.get("options_json"), {})
        kid = str(erow.get("knowledge_point_id") or "").strip()
        sid = str(erow.get("subject_id") or "").strip()
        mid = str(erow.get("module_id") or "").strip()
        gb = str(erow.get("grade_band") or "").strip()
        subj_name = sid
        mod_name = mid
        kc_label = kid
        if registry is not None:
            if sid in STEM_SUBJECT_GRADE_BAND:
                subj_obj = _lookup_atlas_subject(registry, sid)
                if subj_obj is not None:
                    subj_name = subj_obj.name_zh
            if sid in STEM_SUBJECT_GRADE_BAND and hasattr(registry, "_subject_dirs"):
                subj_obj = _lookup_atlas_subject(registry, sid)
                mod_map = {m.module_id: m for m in subj_obj.modules} if subj_obj is not None else {}
            else:
                mod_map = _build_atlas_module_map(registry)
            if mid and mid in mod_map:
                mod_name = mod_map[mid].name_zh
            kc_spec = _lookup_atlas_kc_lazy(registry, kid, target_subject_id=sid)
            if kc_spec is not None:
                kc_label = kc_spec.name_zh
        entry_payload = {
            "id": int(erow["id"]),
            "question": str(erow.get("question") or ""),
            "question_type": str(erow.get("question_type") or ""),
            "options": opts,
            "correct_answer": str(erow.get("correct_answer") or ""),
            "explanation": str(erow.get("explanation") or ""),
            "difficulty": str(erow.get("difficulty") or ""),
            "source": str(erow.get("source") or ""),
            "grade_band": gb,
            "subject_id": sid,
            "subject_name": subj_name,
            "module_id": mid,
            "module_name": mod_name,
            "knowledge_point_id": kid,
            "kc_label": kc_label,
            "taxonomy_source": str(erow.get("taxonomy_source") or ""),
            "resolved": bool(erow.get("resolved")),
            "bookmarked": bool(erow.get("bookmarked")),
            "links": {
                "session_id": str(erow.get("session_id") or ""),
                "session_title": str(erow.get("session_title") or ""),
                "turn_id": str(erow.get("turn_id") or ""),
                "material_id": str(erow.get("material_id") or ""),
                "material_title": str(erow.get("material_title") or ""),
                "section_id": str(erow.get("section_id") or ""),
                "section_title": str(erow.get("section_title") or ""),
                "mastery_path_id": str(erow.get("mastery_path_id") or ""),
            },
        }

        rs_row = conn.execute(
            "SELECT * FROM practice_review_state WHERE entry_id = ?",
            (int(entry_id),),
        ).fetchone()
        if rs_row is not None:
            rs = dict(rs_row)
            r_now = (
                compute_card_retrievability(rs, moment)
                if rs.get("last_review_at") is not None
                else None
            )
            review_state = {
                "is_mistake": bool(rs.get("is_mistake")),
                "due_at": rs.get("due_at"),
                "interval_days": float(rs.get("interval_days") or 1.0),
                "ease": float(rs.get("ease") or 2.5),
                "stability": rs.get("stability"),
                "difficulty": rs.get("difficulty"),
                "card_state": str(rs.get("card_state") or "review"),
                "streak": int(rs.get("streak") or 0),
                "lapses": int(rs.get("lapses") or 0),
                "review_count": int(rs.get("review_count") or 0),
                "last_review_at": rs.get("last_review_at"),
                "suspended": bool(rs.get("suspended")),
                "version": int(rs.get("version") or 0),
                "retrievability": round(r_now, 4) if r_now is not None else None,
                "effective_anchor_at": rs.get("effective_anchor_at"),
                "last_explicit_stability": rs.get("last_explicit_stability"),
                "consecutive_implicit_count": int(rs.get("consecutive_implicit_count") or 0),
            }
        else:
            review_state = None

        appeals_by_req: dict[str, dict[str, Any]] = {}
        if conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_appeals'"
        ).fetchone():
            for arow in conn.execute(
                "SELECT * FROM practice_appeals WHERE entry_id = ? ORDER BY created_at DESC",
                (int(entry_id),),
            ).fetchall():
                ad = dict(arow)
                req = str(ad.get("review_request_id") or "")
                if req and req not in appeals_by_req:
                    appeals_by_req[req] = ad

        ev_cols = {
            str(r[1])
            for r in conn.execute("PRAGMA table_info(practice_review_events)").fetchall()
        }
        has_art = bool(
            conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_attempt_artifacts'"
            ).fetchone()
        )
        art_join = (
            "LEFT JOIN practice_attempt_artifacts art ON art.artifact_id = e.artifact_id AND e.artifact_id != ''"
            if (has_art and "artifact_id" in ev_cols)
            else ""
        )
        ev_rows = conn.execute(
            f"""
            SELECT e.*,
                   {"art.artifact_id AS art_id, art.grading_mode AS art_grading_mode, art.score_earned, art.score_max, art.score_ratio, art.earliest_error_step, art.earliest_error_text, art.error_category, art.bug_tag, art.misconception_code AS art_mc_code, art.feedback_summary, art.transcribed_steps_json, art.step_verdicts_json, art.rubric_items_json, art.scratchpad_images_json" if art_join else "'' AS art_id"}
            FROM practice_review_events e
            {art_join}
            WHERE e.entry_id = ?
            ORDER BY e.reviewed_at ASC, e.rowid ASC
            """,  # nosec B608
            (int(entry_id),),
        ).fetchall()

        attempts: list[dict[str, Any]] = []
        seen_assess_ids: set[str] = set()
        for idx, ev in enumerate(ev_rows, start=1):
            ed = dict(ev)
            req_id = str(ed["request_id"])
            if req_id.startswith("assess:"):
                seen_assess_ids.add(req_id[7:])
            out = _safe_json_loads(ed.get("outcome_json"), {})
            is_cram = bool(ed.get("is_cram") or out.get("cram_only"))
            mc_code = str(
                ed.get("misconception_code")
                or ed.get("art_mc_code")
                or out.get("misconception_code")
                or ""
            ).strip()
            mc_tag, mc_bridge, _ = _lookup_misconception_meta(mc_code, language=language)
            imgs = _safe_json_loads(ed.get("scratchpad_images_json"), [])
            steps = _safe_json_loads(ed.get("step_verdicts_json"), [])
            transcribed = _safe_json_loads(ed.get("transcribed_steps_json"), [])
            rubric = _safe_json_loads(ed.get("rubric_items_json"), [])
            appeal = appeals_by_req.get(req_id)
            attempts.append(
                {
                    "attempt_number": idx,
                    "attempt_key": f"ev:{req_id}",
                    "request_id": req_id,
                    "session_run_id": str(ed.get("session_run_id") or out.get("session_run_id") or ""),
                    "occurred_at": float(ed["reviewed_at"] or 0.0),
                    "undone_at": ed.get("undone_at"),
                    "rating": str(ed.get("rating") or ""),
                    "user_answer": str(ed.get("answer") or ""),
                    "is_correct": out.get("correct") if out.get("correct") in (True, False) else None,
                    "self_report": bool(out.get("self_report")),
                    "hint_level_used": int(ed.get("hint_level_used") or 0),
                    "answer_revealed": bool(ed.get("answer_revealed")),
                    "is_cram": is_cram,
                    "response_time_ms": ed.get("response_time_ms"),
                    "cbm_quadrant": str(out.get("cbm_quadrant") or ""),
                    "confidence": out.get("confidence"),
                    "artifact_id": str(ed.get("art_id") or ed.get("artifact_id") or ""),
                    "grading_mode": str(ed.get("art_grading_mode") or out.get("grading_mode") or ""),
                    "score_earned": ed.get("score_earned"),
                    "score_max": ed.get("score_max"),
                    "score_ratio": ed.get("score_ratio") or out.get("rubric_score_ratio"),
                    "earliest_error_step": ed.get("earliest_error_step"),
                    "earliest_error_text": str(ed.get("earliest_error_text") or ""),
                    "error_category": str(ed.get("error_category") or ""),
                    "bug_tag": str(ed.get("bug_tag") or ""),
                    "misconception_code": mc_code,
                    "misconception_tag": mc_tag,
                    "misconception_bridge": mc_bridge,
                    "feedback_summary": str(ed.get("feedback_summary") or ""),
                    "transcribed_steps": transcribed,
                    "step_verdicts": steps,
                    "rubric_items": rubric,
                    "scratchpad_image_urls": [
                        str(im["url"]) for im in imgs if isinstance(im, dict) and im.get("url")
                    ],
                    "appeal": appeal,
                }
            )

        # Track B unmirrored assessment_attempts
        if conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='assessment_attempts'"
        ).fetchone():
            for arow in conn.execute(
                """
                SELECT * FROM assessment_attempts
                WHERE notebook_entry_id = ?
                ORDER BY occurred_at ASC, rowid ASC
                """,
                (int(entry_id),),
            ).fetchall():
                ad = dict(arow)
                aid = str(ad["attempt_id"])
                if aid in seen_assess_ids:
                    continue
                aa_json = _safe_json_loads(ad.get("assessment_json"), {})
                ares = str(ad.get("result") or "").lower()
                aa_correct = (
                    True if ares == "correct" else (False if ares in {"incorrect", "partial"} else None)
                )
                aa_rt = aa_json.get("response_time")
                try:
                    aa_rt_ms = int(float(aa_rt) * 1000) if aa_rt is not None else None
                except (TypeError, ValueError):
                    aa_rt_ms = None
                attempts.append(
                    {
                        "attempt_number": len(attempts) + 1,
                        "attempt_key": f"assess:{aid}",
                        "request_id": "",
                        "session_run_id": "",
                        "occurred_at": float(ad.get("occurred_at") or 0.0),
                        "undone_at": None,
                        "rating": "good" if aa_correct is True else ("again" if aa_correct is False else ""),
                        "user_answer": str(
                            aa_json.get("user_answer")
                            or aa_json.get("student_answer")
                            or aa_json.get("answer")
                            or ""
                        ),
                        "is_correct": aa_correct,
                        "self_report": False,
                        "hint_level_used": int(aa_json.get("hints_used") or 0),
                        "answer_revealed": bool(aa_json.get("answer_revealed")),
                        "is_cram": False,
                        "response_time_ms": aa_rt_ms,
                        "cbm_quadrant": "",
                        "confidence": None,
                        "artifact_id": "",
                        "grading_mode": str(
                            aa_json.get("grading_method") or ad.get("assessment_type") or ""
                        ),
                        "score_earned": None,
                        "score_max": None,
                        "score_ratio": None,
                        "earliest_error_step": None,
                        "earliest_error_text": "",
                        "error_category": "",
                        "bug_tag": "",
                        "misconception_code": "",
                        "misconception_tag": "",
                        "misconception_bridge": "",
                        "feedback_summary": str(ad.get("ai_judgment") or ""),
                        "transcribed_steps": [],
                        "step_verdicts": [],
                        "rubric_items": [],
                        "scratchpad_image_urls": [],
                        "appeal": None,
                    }
                )
            attempts.sort(key=lambda x: (x["occurred_at"], x["attempt_key"]))
            for idx, att in enumerate(attempts, start=1):
                att["attempt_number"] = idx

        transfer_challenges: list[dict[str, Any]] = []
        if conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_transfer_challenges'"
        ).fetchone():
            for trow in conn.execute(
                """
                SELECT * FROM practice_transfer_challenges
                WHERE entry_id = ?
                ORDER BY created_at DESC
                """,
                (int(entry_id),),
            ).fetchall():
                td = dict(trow)
                transfer_challenges.append(
                    {
                        "challenge_id": str(td.get("challenge_id") or ""),
                        "question": str(td.get("question") or ""),
                        "question_mode": str(td.get("question_mode") or ""),
                        "verified": bool(td.get("verified")),
                        "passed": None if td.get("passed") is None else bool(td["passed"]),
                        "diagnosis_tag": str(td.get("diagnosis_tag") or ""),
                        "created_at": float(td.get("created_at") or 0.0),
                        "verified_at": td.get("verified_at"),
                    }
                )

    return {
        "entry": entry_payload,
        "review_state": review_state,
        "attempts": attempts,
        "transfer_challenges": transfer_challenges,
    }


def _pitfall_finding_allowed(
    conn: sqlite3.Connection,
    *,
    user_id: str,
    workspace_id: str,
    page_key: str,
    payload: dict[str, Any],
    allowed_material_ids: set[str] | frozenset[str] | None,
) -> bool:
    if allowed_material_ids is None:
        return True
    payload_mid = str(payload.get("material_id") or "").strip()
    if payload_mid and payload_mid not in allowed_material_ids:
        return False
    if not str(page_key or "").startswith("books/"):
        return True
    resolved_mid = ""
    if conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='wiki_pages'"
    ).fetchone():
        row = conn.execute(
            "SELECT material_id FROM wiki_pages WHERE user_id = ? AND workspace_id = ? AND page_key = ? LIMIT 1",
            (user_id, workspace_id, page_key),
        ).fetchone()
        if row and row[0]:
            resolved_mid = str(row[0]).strip()
    if resolved_mid:
        return resolved_mid in allowed_material_ids
    try:
        from deeptutor.services.wiki.paths import book_folder_slug

        parts = page_key.split("/")
        if len(parts) == 3 and "_" in parts[1]:
            mid8 = parts[1].rsplit("_", 1)[-1]
            return any(book_folder_slug("", m).endswith(f"_{mid8}") for m in allowed_material_ids)
    except Exception:
        return False
    return False


def load_pre_review_pitfall_card(
    db_path: Path | None = None,
    *,
    user_id: str | None = None,
    workspace_id: str | None = None,
    all_workspaces: bool = False,
    allowed_material_ids: set[str] | frozenset[str] | None = None,
) -> dict[str, Any] | None:
    """Strictly read-only loader for at most 1 open ``fsrs_decay_pitfall`` card."""
    try:
        if db_path is None:
            from deeptutor.services.wiki.schema import default_wiki_db_path

            target_db = default_wiki_db_path()
        else:
            target_db = Path(db_path)
        if not target_db.is_file():
            return None

        if user_id is None:
            from deeptutor.multi_user.context import current_account_id

            uid = str(current_account_id() or "").strip() or "local"
        else:
            uid = str(user_id or "").strip() or "local"

        raw_ws = workspace_id
        if raw_ws is None and not all_workspaces:
            try:
                from deeptutor.services.workspace.context import current_workspace_id

                raw_ws = current_workspace_id()
            except Exception:
                raw_ws = ""
        clean_ws = str(raw_ws or "").strip()
        if all_workspaces or clean_ws == "*":
            filter_ws: str | None = None
        else:
            filter_ws = clean_ws or "default"

        with open_sqlite(target_db, timeout=6.0, row_factory=sqlite3.Row) as conn:
            if not conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='wiki_lint_findings'"
            ).fetchone():
                return None

            clauses = [
                "user_id = ?",
                "rule_code = 'fsrs_decay_pitfall'",
                "status = 'open'",
            ]
            params: list[Any] = [uid]
            if filter_ws is not None:
                clauses.append("workspace_id = ?")
                params.append(filter_ws)

            rows = conn.execute(
                f"""SELECT finding_id, workspace_id, page_key, atlas_kc_id,
                           severity, summary, payload_json, updated_at
                    FROM wiki_lint_findings
                    WHERE {' AND '.join(clauses)}
                    ORDER BY CASE severity
                        WHEN 'critical' THEN 0
                        WHEN 'warning' THEN 1
                        ELSE 2
                    END, updated_at DESC
                    LIMIT 10""",  # nosec B608
                tuple(params),
            ).fetchall()
            if not rows:
                return None

            has_triage = (
                conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='mistake_triage_tags'"
                ).fetchone()
                is not None
            )
            has_cog_kcs = (
                conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='cognitive_kcs'"
                ).fetchone()
                is not None
            )

            for r in rows:
                row_ws = str(r["workspace_id"] or "default")
                page_key = str(r["page_key"] or "")
                raw_payload = _safe_json_loads(r["payload_json"], {})
                payload = raw_payload if isinstance(raw_payload, dict) else {}
                if not _pitfall_finding_allowed(
                    conn,
                    user_id=uid,
                    workspace_id=row_ws,
                    page_key=page_key,
                    payload=payload,
                    allowed_material_ids=allowed_material_ids,
                ):
                    continue

                kc_id = str(r["atlas_kc_id"] or "").strip()
                kc_title = ""
                if kc_id and has_cog_kcs:
                    crow = conn.execute(
                        """SELECT display_name FROM cognitive_kcs
                           WHERE (user_id = ? OR origin_kind = 'bootstrap')
                             AND workspace_id = ? AND kc_id = ? AND deleted_at IS NULL
                           LIMIT 1""",
                        (uid, row_ws, kc_id),
                    ).fetchone()
                    if crow and crow["display_name"]:
                        kc_title = str(crow["display_name"]).strip()
                if not kc_title and kc_id:
                    try:
                        from deeptutor.services.wiki.compiler import _kc_display_info

                        kc_title = str(_kc_display_info(kc_id).get("title") or "").strip()
                    except Exception:
                        kc_title = ""
                if not kc_title:
                    kc_title = kc_id

                top_reason_dim = str(payload.get("top_reason_dim") or "").strip()
                if not top_reason_dim and kc_id and has_triage:
                    trow = conn.execute(
                        """SELECT reason_dim, COUNT(*) AS cnt
                           FROM mistake_triage_tags
                           WHERE user_id = ? AND workspace_id = ? AND kc_id = ?
                           GROUP BY reason_dim
                           ORDER BY cnt DESC
                           LIMIT 1""",
                        (uid, row_ws, kc_id),
                    ).fetchone()
                    if trow and trow["reason_dim"]:
                        top_reason_dim = str(trow["reason_dim"]).strip()

                ret_raw = payload.get("retrievability")
                try:
                    retrievability = float(ret_raw) if ret_raw is not None else None
                except (TypeError, ValueError):
                    retrievability = None

                summary = str(r["summary"] or "").strip()
                preview = str(payload.get("pitfall_card_preview") or summary or "")[:180]
                return {
                    "finding_id": str(r["finding_id"]),
                    "page_key": page_key,
                    "atlas_kc_id": kc_id,
                    "kc_title": kc_title,
                    "severity": str(r["severity"] or "warning"),
                    "summary": summary,
                    "preview": preview,
                    "retrievability": retrievability,
                    "top_reason_dim": top_reason_dim,
                    "updated_at": float(r["updated_at"] or 0.0),
                }
        return None
    except Exception:  # noqa: BLE001
        logger.debug("load_pre_review_pitfall_card degraded", exc_info=True)
        return None


__all__ = [
    "get_question_attempt_archive",
    "get_subject_diagnosis",
    "get_subject_diagnosis_multi",
    "get_subjects_overview",
    "get_subjects_overview_multi",
    "launch_prereq_detour",
    "launch_prereq_detour_multi",
    "list_attempt_history",
    "list_attempt_history_multi",
    "load_pre_review_pitfall_card",
]
