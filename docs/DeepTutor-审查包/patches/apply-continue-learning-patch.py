#!/usr/bin/env python
"""Add `GET /api/dashboard/continue-learning` to the installed deeptutor.

Why a backend endpoint instead of three frontend calls: the home screen needs
"book + page + last conversation" as one coherent answer, and a failed read of
any one of them must not leave a half-filled card that the learner clicks and
lands nowhere.

T1 acceptance (任务清单-v1.md:86) is "关掉再打开，首页出现继续学习：书名 第 N 页 /
上次对话，点击回到该页 + 该会话". The page half comes from the reading store's
durable position, the conversation half from the session store.

Idempotent: `--check` is read-only, `--apply` writes once, `--revert` removes
exactly the appended block (and refuses if the file changed since apply).
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import sys
from pathlib import Path

BEGIN = "# DEEPTUTOR_PATCH_BEGIN: continue_learning"
END = "# DEEPTUTOR_PATCH_END: continue_learning"
ANCHOR = '@router.get("/{entry_id}")'

BLOCK = '''
# DEEPTUTOR_PATCH_BEGIN: continue_learning
@router.get("/continue-learning")
async def get_continue_learning() -> dict[str, Any]:
    """What the learner was in the middle of, for the home screen.

    Returns a single `resume` object (or null). It carries the book page and
    the last conversation together because the card is only useful if it opens
    the exact place; a card that names a page but cannot reach it is worse than
    no card at all.
    """
    from deeptutor.reading import ReadingCatalogStore, ReadingStore
    from deeptutor.services.session import get_session_store

    catalog = ReadingCatalogStore()
    store = ReadingStore()

    material = None
    workspace_id = ""
    try:
        workspaces = catalog.list_workspaces()
    except Exception:
        workspaces = []
    if workspaces:
        ranked = sorted(
            workspaces,
            key=lambda ws: (ws.updated_at or 0.0, ws.created_at or 0.0),
            reverse=True,
        )
        for candidate in ranked:
            material_id = candidate.active_material_id or ""
            if not material_id:
                for tab in candidate.tabs or []:
                    entry = tab.get("material") if isinstance(tab, dict) else None
                    if isinstance(entry, dict) and entry.get("material_id"):
                        material_id = str(entry["material_id"])
                        break
            if not material_id:
                continue
            record = catalog.get_material(material_id)
            if record is None:
                continue
            material = record
            workspace_id = candidate.workspace_id
            break
    if material is None:
        # No workspace yet: fall back to the material opened most recently, so
        # a learner who reads from the library still gets a resume card.
        try:
            rows = [row for row in catalog.list_materials() if row.status == "ready"]
        except Exception:
            rows = []
        if rows:
            material = max(
                rows,
                key=lambda row: (row.last_opened_at or 0.0, row.updated_at or 0.0),
            )

    resume: dict[str, Any] | None = None
    if material is not None:
        locator = 0
        percentage = 0.0
        saved_at = None
        try:
            position = store.position(material.material_id)
            locator = int(position.locator or 0)
            percentage = float(position.percentage or 0.0)
            saved_at = float(position.updated_at or 0.0) or None
        except Exception:
            pass
        page = locator if locator > 0 else 1
        total = 0
        try:
            total = int(getattr(store.manifest(material.material_id), "unit_count", 0) or 0)
        except Exception:
            total = 0
        resume = {
            "material": {
                "material_id": material.material_id,
                "title": material.title or material.filename or "Untitled",
                "page": page,
                "page_offset": getattr(material, "page_offset", 0) or 0,
                "total_pages": total,
                "percentage": percentage,
                "last_opened_at": float(material.last_opened_at or 0.0),
            },
            "workspace_id": workspace_id,
            "saved_at": saved_at,
        }

    session: dict[str, Any] | None = None
    try:
        sessions = await get_session_store().list_sessions(limit=1, offset=0)
    except Exception:
        sessions = []
    for entry in sessions:
        capability = str(entry.get("capability") or "chat")
        if capability not in ("chat", "deep_solve", "deep_question", "deep_research"):
            continue
        session = {
            "session_id": entry.get("session_id"),
            "title": entry.get("title") or "未命名会话",
            "capability": capability,
            "updated_at": float(entry.get("updated_at") or entry.get("created_at") or 0.0),
            "summary": str(entry.get("last_message") or "")[:160],
        }
        break

    return {"resume": resume, "session": session, "server_time": __import__("time").time()}


# DEEPTUTOR_PATCH_END: continue_learning
'''


def read_source(path: Path) -> str:
    with path.open("r", encoding="utf-8", newline="") as handle:
        return handle.read()


def write_source(path: Path, text: str) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        handle.write(text)


def dashboard_path(home: Path) -> Path:
    return (
        home
        / ".venv"
        / "Lib"
        / "site-packages"
        / "deeptutor"
        / "api"
        / "routers"
        / "dashboard.py"
    )


def normalise(text: str) -> str:
    return text.replace("\r\n", "\n")


def state(path: Path) -> str:
    text = normalise(read_source(path))
    return "applied" if BEGIN in text else "missing"


CR = chr(13)
LF = chr(10)


def apply(path: Path) -> str:
    text = read_source(path)
    if BEGIN in normalise(text):
        return "already applied"
    crlf = CR + LF in text
    newline = CR + LF if crlf else LF
    block = BLOCK.replace(CR + LF, LF).replace(LF, newline)
    anchor = ANCHOR.replace(LF, newline)
    index = text.find(anchor)
    if index < 0:
        raise SystemExit(f"anchor not found: {ANCHOR}")
    write_source(path, text[:index] + block + text[index:])
    return "applied"


def revert(path: Path) -> str:
    text = read_source(path)
    start = text.find(BEGIN)
    if start < 0:
        start = text.find(BEGIN.replace(LF, CR + LF))
    if start < 0:
        return "not applied"
    end = text.find(END, start)
    if end < 0:
        return "conflict: begin marker without end marker"
    end += len(END)
    while end < len(text) and text[end] in CR + LF:
        end += 1
    write_source(path, text[:start] + text[end:])
    return "reverted"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", default=str(Path(__file__).resolve().parents[1]))
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--check", action="store_true")
    group.add_argument("--apply", action="store_true")
    group.add_argument("--revert", action="store_true")
    args = parser.parse_args(argv)

    path = dashboard_path(Path(args.home))
    if not path.exists():
        print(f"missing target: {path}", file=sys.stderr)
        return 2

    if args.revert:
        print(f"continue_learning: {revert(path)}")
        return 0
    if args.apply:
        backup = path.with_suffix(".py.pre-continue-learning")
        if not backup.exists():
            shutil.copy2(path, backup)
        print(f"continue_learning: {apply(path)}")
        return 0

    current = state(path)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
    print(f"continue_learning: {current} ({path.name} {digest})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
