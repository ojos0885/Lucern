"""Account-level indexes across content stores, without changing their isolation.

Only explicit account queries span the catalog. Content reads and mutations still resolve exactly
one workspace from the request. Every row names its authoritative source,
including legacy records whose preferences contain no workspace id.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict, deque
from collections.abc import Awaitable, Callable
import heapq
import json
import logging
import math
from typing import Any

from deeptutor.services.workspace import get_content_workspace_service
from deeptutor.services.workspace.context import workspace_context

logger = logging.getLogger(__name__)


async def read_workspace_indexes(
    reader: Callable[[], Awaitable[list[dict[str, Any]]]],
) -> tuple[list[dict[str, Any]], list[str]]:
    catalog = get_content_workspace_service().list_workspaces()
    names = {row["workspace_id"]: row["display_name"] for row in catalog}
    # Archived workspaces are hidden everywhere else (the picker and the
    # catalog resolve path both skip them), so polling them here only reports
    # a folder the learner has already retired.
    ids = [""] + [
        row["workspace_id"]
        for row in catalog
        if row["kind"] == "workspace" and not row.get("archived")
    ]
    rows: list[dict[str, Any]] = []
    unavailable: list[str] = []
    for workspace_id in dict.fromkeys(ids):
        try:
            with workspace_context(workspace_id):
                rows.extend(
                    {
                        **row,
                        "content_workspace_id": workspace_id,
                        "content_workspace_name": names.get(workspace_id, ""),
                    }
                    for row in await reader()
                )
        except Exception:
            # One offline folder must not hide the rest of the account history.
            logger.warning(
                "Workspace navigation index unavailable: %s", workspace_id, exc_info=True
            )
            unavailable.append(workspace_id)
    return rows, unavailable


Cursor = tuple[float, str, str]
MAX_TARGETS = 50


def _origins() -> dict[str, str]:
    names = {"": ""}
    for row in get_content_workspace_service().list_workspaces():
        if not row.get("archived") and (row["kind"] == "workspace" or not row["workspace_id"]):
            names[row["workspace_id"]] = row["display_name"]
    return names


def _identifier(value, *, empty=False):
    if (not isinstance(value, str) or len(value) > 256 or value != value.strip()
            or (not empty and not value) or any(ord(c) < 32 or 0xD800 <= ord(c) <= 0xDFFF for c in value)):
        raise ValueError("Invalid session or workspace identifier")
    return value


def _cursor(value: str) -> Cursor:
    if len(value) > 2048:
        raise ValueError("Invalid session cursor")
    data = json.loads(value)
    if not isinstance(data, list) or len(data) != 3:
        raise ValueError("Invalid session cursor")
    stamp, origin, sid = data
    if type(stamp) not in (int, float) or not 0 <= stamp < 1e20 or not math.isfinite(stamp):
        raise ValueError("Invalid session timestamp")
    return stamp, _identifier(origin, empty=True), _identifier(sid)


async def _hydrate(names, groups, unavailable, *, polling, stores=None):
    from deeptutor.services.session import get_session_store

    found = {}
    for origin, ids in groups.items():
        try:
            with workspace_context(origin):
                store = stores[origin] if stores is not None else await asyncio.to_thread(get_session_store)
                rows = await store.visible_summaries(ids, polling=polling)
            for row in rows:
                sid = row["session_id"]
                if sid in ids:
                    found[origin, sid] = {
                        **row,
                        "content_workspace_id": origin,
                        "content_workspace_name": names[origin],
                    }
        except Exception:
            logger.warning("Session summary unavailable: %s", origin, exc_info=True)
            unavailable.add(origin)
    return found


async def session_targets(targets: list[str]) -> dict:
    """Each repeated target query value encodes one [content workspace, session] pair."""
    if not 1 <= len(targets) <= MAX_TARGETS:
        raise ValueError("Request between 1 and 50 session targets")
    names = await asyncio.to_thread(_origins)
    pairs = {}
    for raw in targets:
        if len(raw) > 2048:
            raise ValueError("Invalid session target")
        data = json.loads(raw)
        if not isinstance(data, list) or len(data) != 2:
            raise ValueError("Invalid session target")
        origin = _identifier(data[0], empty=True)
        if origin not in names:
            raise ValueError("Workspace is not available to this account")
        pairs[origin, _identifier(data[1])] = None
    groups = defaultdict(list)
    for origin, sid in pairs:
        groups[origin].append(sid)
    unavailable = set()
    rows = await _hydrate(names, groups, unavailable, polling=True)
    return {
        "sessions": [rows[key] for key in pairs if key in rows],
        "unavailable_workspaces": sorted(unavailable),
    }


async def session_index(limit: int, offset: int, *, cursor: str | None = None) -> dict[str, Any]:
    """Merge bounded key buffers. Only the requested page needs full summaries."""
    from deeptutor.services.session import get_session_store

    if not 1 <= limit <= 200 or offset < 0 or (cursor is not None and offset):
        raise ValueError("Use either an offset or a session cursor")
    after = _cursor(cursor) if cursor is not None else None
    names = await asyncio.to_thread(_origins)
    unavailable = set()
    heap = []
    buffers = {ws: deque() for ws in names}
    exhausted = set()
    stores = {}
    chunk = min(100, max(1, math.ceil((limit + 1) / len(names))))

    async def advance(ws, boundary):
        queue = buffers[ws]
        if not queue and ws not in exhausted:
            try:
                with workspace_context(ws):
                    if ws not in stores:
                        stores[ws] = await asyncio.to_thread(get_session_store)
                    keys = await stores[ws].navigation_keys(ws, boundary, chunk)
                queue.extend(keys)
                if len(keys) < chunk:
                    exhausted.add(ws)
            except Exception:
                logger.warning("Workspace navigation unavailable: %s", ws, exc_info=True)
                unavailable.add(ws)
                return
        if queue:
            stamp, sid = queue.popleft()
            heapq.heappush(heap, (-stamp, ws, sid))

    for ws in names:
        await advance(ws, after)
    page = []
    groups = defaultdict(list)
    skip = offset
    while heap and len(page) < limit:
        negative, ws, sid = heapq.heappop(heap)
        after = (-negative, ws, sid)
        if skip:
            skip -= 1
        else:
            page.append((ws, sid))
            groups[ws].append(sid)
        await advance(ws, after)

    rows = await _hydrate(names, groups, unavailable, polling=False, stores=stores)
    return {
        "sessions": [rows[key] for key in page if key in rows],
        "limit": limit,
        "offset": offset,
        "has_more": bool(heap),
        "next_cursor": json.dumps(after, ensure_ascii=False, separators=(",", ":")) if heap else None,
        "unavailable_workspaces": sorted(unavailable),
    }
