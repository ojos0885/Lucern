"""Guarantee the two starter invariants the prompt alone could not hold.

The prompt now asks for self-contained lines and for nine proposals, but a model
still emits "定理 5.3 中 l1 与 l2 的大小讲究" and the reroll endpoint still
returns the whole pool, so the home screen renders nine lines at once and one of
them is unreadable. This patch enforces both in code:

1. ``_sanitize`` drops any line whose only anchor is a bare numbered reference
   (定理 5.3 / 第 3 章 / 第 7 题 …) when the line never names the course or
   document it comes from.
2. ``refresh_suggestions`` hands back the next three-line window instead of the
   whole pool, so the reroll button behaves like the page load it replaces.

Idempotent; ``--check`` / ``--revert`` supported.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys

HOME = os.environ.get("DEEPTUTOR_HOME")
TARGET_REL = Path(".venv/Lib/site-packages/deeptutor/services/suggestions.py")
MARKER = "# DEEPTUTOR_PATCH: starter_label_guard"


def _root() -> Path:
    if HOME:
        return Path(HOME).resolve()
    return Path(__file__).resolve().parents[1]


def _target() -> Path:
    return _root() / TARGET_REL


HELPER = '''

# ── Self-contained labels ────────────────────────────────────────────────

# Numbered references that mean nothing once the conversation that mentioned
# them is out of sight ("定理 5.3", "第 3 章", "习题 12").
_BARE_REFERENCE = re.compile(
    r"(定理|引理|推论|命题|例|例题|习题|公式|性质|定义|注|注记)\\s*[0-9０-９一二三四五六七八九十]"
    r"|第\\s*[0-9０-９一二三四五六七八九十]+\\s*(章|节|讲|回|部分|题)"
)
# Naming any of these means the line already says where the reference belongs.
_CONTEXT_MARKERS = ("《", "》", "高等数学", "线性代数", "数学分析", "概率论", "数理统计", "离散数学", "微积分")


def _self_contained(label: str) -> bool:
    """False when the line leans on a numbered item without naming its source."""
    if not _BARE_REFERENCE.search(label):
        return True
    return any(marker in label for marker in _CONTEXT_MARKERS)


''' + MARKER + "\n"

# `re` is not imported by the module today; the helper needs it.
IMPORT_OLD = "import json\n"
IMPORT_NEW = "import json\nimport re\n"

SANITIZE_OLD = """        if len(label) > max_label or len(prompt) > max_prompt:
            continue
"""
SANITIZE_NEW = """        if len(label) > max_label or len(prompt) > max_prompt:
            continue
        if not _self_contained(label):
            # The prompt asks for this, but a model still occasionally hands
            # back "定理 5.3 里 l1 和 l2 的大小关系" with no book attached —
            # unreadable on a home screen. One fewer line beats one line the
            # learner cannot act on.
            continue
"""

REFRESH_OLD = """    async def generate():
        language = _output_language()
        material = await asyncio.to_thread(_collect_material, _trace_count())
        return await _generate_and_cache(language, material)
"""
REFRESH_NEW = """    async def generate():
        language = _output_language()
        material = await asyncio.to_thread(_collect_material, _trace_count())
        return _sliced(await _generate_and_cache(language, material))
"""

SLICED = '''

def _sliced(value: "SuggestionSet") -> "SuggestionSet":
    """The next three-line window of *value*.

    Both the page load and the reroll end up here: the cache holds the whole
    pool, and what a caller renders is always three lines. Returning the pool
    from ``/suggestions/refresh`` was what put nine rows on the home screen.
    """
    if len(value.suggestions) <= _COUNT:
        return value
    window = _rotated(value.suggestions)
    return SuggestionSet(
        suggestions=window,
        language=value.language,
        generated_at=value.generated_at,
        fingerprint=value.fingerprint,
        status=value.status,
    )

''' + MARKER + "_sliced\n"

# `_rotated` is defined by apply-starter-rotation-patch.py; refuse to run without it.
ROTATION_CHECK = "def _rotated("


def _patch() -> bool:
    path = _target()
    if not path.exists():
        raise SystemExit(f"not found: {path}")
    text = path.read_text(encoding="utf-8")
    if MARKER in text:
        return False
    if ROTATION_CHECK not in text:
        raise SystemExit("requires apply-starter-rotation-patch.py first")

    for old in (IMPORT_OLD, SANITIZE_OLD, REFRESH_OLD):
        if old not in text:
            raise SystemExit(f"anchor missing: {old.splitlines()[0][:60]}")

    text = text.replace(IMPORT_OLD, IMPORT_NEW, 1)
    text = text.replace(SANITIZE_OLD, SANITIZE_NEW, 1)
    text = text.replace(REFRESH_OLD, REFRESH_NEW, 1)

    anchor = "# ── Rotation ──"
    if anchor not in text:
        raise SystemExit("anchor missing: rotation banner")
    text = text.replace(anchor, HELPER.strip() + "\n\n\n" + anchor, 1)

    tail_anchor = "def get_suggestions"
    idx = text.find(tail_anchor)
    if idx < 0:
        raise SystemExit("anchor missing: get_suggestions")
    text = text[:idx] + SLICED.lstrip() + "\n\n" + text[idx:]
    path.write_text(text, encoding="utf-8")
    return True


def _revert() -> bool:
    path = _target()
    text = path.read_text(encoding="utf-8")
    if MARKER not in text:
        return False
    text = text.replace(HELPER.strip() + "\n\n\n", "", 1)
    text = text.replace(SLICED.lstrip() + "\n\n", "", 1)
    text = text.replace(REFRESH_NEW, REFRESH_OLD, 1)
    text = text.replace(SANITIZE_NEW, SANITIZE_OLD, 1)
    text = text.replace(IMPORT_NEW, IMPORT_OLD, 1)
    path.write_text(text, encoding="utf-8")
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--revert", action="store_true")
    args = parser.parse_args(argv)

    if args.check:
        applied = MARKER in _target().read_text(encoding="utf-8")
        print("applied" if applied else f"not applied ({_target()})")
        return 0 if applied else 1
    if args.revert:
        print("reverted" if _revert() else "not applied")
        return 0
    print("patched" if _patch() else "already applied")
    return 0


if __name__ == "__main__":
    sys.exit(main())
