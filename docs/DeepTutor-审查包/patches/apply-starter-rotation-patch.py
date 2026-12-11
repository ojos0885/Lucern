"""Rotate the home-screen starter suggestions, and require self-contained labels.

Two changes to ``deeptutor/services/suggestions.py``:

1. **A pool, not a single trio.** The model now returns up to nine proposals and
   the cache keeps them all; each read hands out a three-line window that advances
   every time. Before this, a page refresh re-served the same three lines until the
   six-hour TTL expired, which made the slot look frozen.

2. **Self-contained labels.** A line like "定理5.3里l1和l2大小关系的作用" is
   unreadable once the conversation that mentioned 定理 5.3 is out of sight. The
   prompts now require the subject to be named whenever a line refers to a numbered
   item, so the label still means something on its own.

Idempotent; ``--check`` and ``--revert`` are supported.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys

HOME = os.environ.get("DEEPTUTOR_HOME")
TARGET_REL = Path(
    ".venv/Lib/site-packages/deeptutor/services/suggestions.py"
)


def _root() -> Path:
    if HOME:
        return Path(HOME).resolve()
    return Path(__file__).resolve().parents[1]


def _target() -> Path:
    return _root() / TARGET_REL


MARKER = "# DEEPTUTOR_PATCH: starter_rotation"

COUNT_OLD = '_COUNT = 3\n'
COUNT_NEW = (
    '_COUNT = 3\n'
    '# How many proposals the cache holds. Only _COUNT of them are shown at a\n'
    '# time; a page refresh advances the window, so three lines that no longer\n'
    '# fit the day\'s work are never the only thing on screen.\n'
    '_POOL_COUNT = 9\n'
)

SANITIZE_OLD = '    return tuple(items[:_COUNT]) if len(items) >= _COUNT else ()\n'
SANITIZE_NEW = (
    '    # Keep the whole pool: the reader shows a window of _COUNT and advances\n'
    '    # it on every read. Three usable lines are still the floor, because fewer\n'
    '    # than that reads as a rendering bug rather than a choice.\n'
    '    return tuple(items[:_POOL_COUNT]) if len(items) >= _COUNT else ()\n'
)

ROTATION_FUNC = '''

# ── Rotation ─────────────────────────────────────────────────────────────


def _rotation_path():
    return _cache_path().with_name("starters.spin")


def _rotated(items: tuple["Suggestion", ...]) -> tuple["Suggestion", ...]:
    """The next _COUNT lines of the pool, wrapping around.

    Cheap on purpose: one small file read and write per page load, no model
    call. Consecutive refreshes therefore show different lines, which is what a
    learner expects from reloading the page.
    """
    total = len(items)
    if total <= _COUNT:
        return items
    try:
        start = int((_rotation_path().read_text(encoding="utf-8") or "0").strip() or "0")
    except Exception:
        start = 0
    start %= total
    window = tuple(items[(start + index) % total] for index in range(_COUNT))
    try:
        _rotation_path().parent.mkdir(parents=True, exist_ok=True)
        _rotation_path().write_text(str((start + _COUNT) % total), encoding="utf-8")
    except Exception:
        logger.debug("suggestions rotation counter unwritable", exc_info=True)
    return window


''' + MARKER + "\n"

GET_OLD = '''    if cached is not None and cached.language == language:
        return {
            **cached.to_dict(),
            "stale": not fresh,
'''
GET_NEW = '''    if cached is not None and cached.language == language:
        return {
            **cached.to_dict(),
            "suggestions": [item.to_dict() for item in _rotated(cached.suggestions)],
            "stale": not fresh,
'''

ZH_OLD = '- 只回复一个 JSON 数组，正好 3 个这样的对象。不要有任何解释文字，不要 markdown 代码块。'
ZH_NEW = (
    '- 只回复一个 JSON 数组，3 到 9 个这样的对象（尽量给满 9 个，会在里面轮换展示 3 个）。'
    '不要有任何解释文字，不要 markdown 代码块。\n'
    '- 每一行都要能脱离上下文读懂：如果它指向一个编号（定理 5.3、第 3 章、第 7 题），'
    '必须同时点明它属于哪门课或哪份材料，比如「《高等数学》定理 5.3 为什么要求 $l_1>l_2$」，'
    '而不是「定理 5.3 里 l1 和 l2 大小关系的作用」——后者离开对话就不知道在说什么。'
)

EN_OLD = '- Reply with ONLY a JSON array of exactly 3 such objects. No prose, no markdown fence.'
EN_NEW = (
    '- Reply with ONLY a JSON array of 3 to 9 such objects (prefer 9; three are shown at a\n'
    '  time and they rotate). No prose, no markdown fence.\n'
    '- Every line must stand on its own: if it names a numbered item (Theorem 5.3, Chapter 3,\n'
    '  Question 7), also name the course or document it belongs to — "Why Theorem 5.3 in\n'
    '  Calculus requires l1 > l2", not "The role of the l1/l2 relation in Theorem 5.3", which\n'
    '  means nothing once the conversation that mentioned it is gone.'
)


def _patch() -> bool:
    path = _target()
    if not path.exists():
        raise SystemExit(f"not found: {path}")
    text = path.read_text(encoding="utf-8")
    if MARKER in text:
        return False
    pairs = [
        (COUNT_OLD, COUNT_NEW),
        (SANITIZE_OLD, SANITIZE_NEW),
        (GET_OLD, GET_NEW),
        (ZH_OLD, ZH_NEW),
        (EN_OLD, EN_NEW),
    ]
    for old, new in pairs:
        if old not in text:
            raise SystemExit(f"anchor missing: {old.splitlines()[0][:60]}")
        text = text.replace(old, new, 1)
    anchor = "# ── Public API ──"
    if anchor not in text:
        raise SystemExit("anchor missing: public API banner")
    text = text.replace(anchor, ROTATION_FUNC.strip() + "\n\n\n" + anchor, 1)
    path.write_text(text, encoding="utf-8")
    return True


def _revert() -> bool:
    path = _target()
    if not path.exists():
        raise SystemExit(f"not found: {path}")
    text = path.read_text(encoding="utf-8")
    if MARKER not in text:
        return False
    text = text.replace(ROTATION_FUNC.strip() + "\n\n\n", "", 1)
    for old, new in [
        (COUNT_OLD, COUNT_NEW),
        (SANITIZE_OLD, SANITIZE_NEW),
        (GET_OLD, GET_NEW),
        (ZH_OLD, ZH_NEW),
        (EN_OLD, EN_NEW),
    ]:
        text = text.replace(new, old, 1)
    path.write_text(text, encoding="utf-8")
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="report without writing")
    parser.add_argument("--revert", action="store_true", help="undo the patch")
    args = parser.parse_args(argv)

    if args.check:
        text = _target().read_text(encoding="utf-8")
        print("applied" if MARKER in text else f"not applied ({_target()})")
        return 0 if MARKER in text else 1
    if args.revert:
        print("reverted" if _revert() else "not applied")
        return 0
    print("patched" if _patch() else "already applied")
    return 0


if __name__ == "__main__":
    sys.exit(main())
