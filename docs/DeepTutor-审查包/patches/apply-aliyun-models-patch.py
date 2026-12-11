#!/usr/bin/env python
"""Re-apply the DeepTutor "Aliyun DashScope model discovery" fix.

Why: ``deeptutor start`` is fine after ``pip install -U deeptutor``, but an
upgrade replaces site-packages and silently reverts this local patch, which
makes the Settings → Embedding → "获取模型列表" button fail again with HTTP 400.

What the patch changes (deeptutor/services/settings/provider_probe.py):

* ``discovery_request()`` only special-cased the vendor name ``dashscope``.
  Connections saved with the vendor names ``aliyun`` / ``bailian`` (the
  embedding page uses ``aliyun``) fell through to the generic branch and got
  ``/models`` appended to the *inference* endpoint, e.g.
  ``https://dashscope.aliyuncs.com/api/v1/services/embeddings/multimodal-embedding/multimodal-embedding/models``
  → HTTP 400 every time.
* The catalog of every DashScope lineage lives at ``<host>/api/v1/models``,
  independent of which inference endpoint the connection stores, so the fixed
  code sets that path directly.

Revert policy
-------------
This patch has no inverse edit: the replacement block is a rewrite that cannot
be produced by string substitution in the other direction. ``--revert`` is
therefore rejected explicitly (exit 1) instead of silently applying the patch,
which is what the previous version did.

Usage:
    python patches/apply-aliyun-models-patch.py           # apply if needed
    python patches/apply-aliyun-models-patch.py --check   # report only
    python patches/apply-aliyun-models-patch.py --revert  # refused, see above

Exit codes:
    0 = patched or already patched
    1 = could not patch / revert requested for an irreversible patch
"""

from __future__ import annotations

import os
import argparse
import sys
from pathlib import Path


def _home_root() -> Path:
    """Install root: DEEPTUTOR_HOME when set, else the directory above patches/."""
    override = os.environ.get("DEEPTUTOR_HOME")
    return Path(override).resolve() if override else Path(__file__).resolve().parents[1]


ROOT = _home_root()
TARGET = (
    ROOT
    / ".venv"
    / "Lib"
    / "site-packages"
    / "deeptutor"
    / "services"
    / "settings"
    / "provider_probe.py"
)
MARKER = 'name in {"dashscope", "aliyun", "bailian"}'

OLD = '''    if binding == "ollama":
        path = path.removesuffix("/v1") + "/api/tags"
    elif binding == "dashscope" and (parsed.hostname or "").endswith(".aliyuncs.com"):
        # The official native catalog includes capability metadata and pagination.
        path = path.replace("/compatible-mode/v1", "/api/v1")
        if "/services/" in path:
            path = path.split("/services/", 1)[0]
        path += "/models"
        params = {"page_no": 1, "page_size": 100}
'''

NEW = '''    # DashScope is registered under several vendor names (``dashscope``,
    # ``aliyun``, ``bailian``) and every one of them shares the same native
    # catalog. An embedding-only connection stores the inference endpoint
    # (``/api/v1/services/embeddings/...``) instead of ``/api/v1``, so the old
    # string surgery appended ``/models`` to a path that does not exist and the
    # list request always failed with HTTP 400.
    name = str(binding or "").strip().lower().replace("-", "_")
    if name == "ollama":
        path = path.removesuffix("/v1") + "/api/tags"
    elif name in {"dashscope", "aliyun", "bailian"} and (
        parsed.hostname or ""
    ).endswith(".aliyuncs.com"):
        # The official native catalog includes capability metadata and pagination.
        path = "/api/v1/models"
        params = {"page_no": 1, "page_size": 100}
'''


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="report status only (read-only)")
    parser.add_argument("--revert", action="store_true", help="refused: this patch has no inverse edit")
    args = parser.parse_args(argv)

    if args.revert:
        print(
            "revert not supported: this patch rewrites a block that cannot be restored by "
            "string substitution.\n"
            "Restore the pristine file from a fresh `pip install -r requirements-lock.txt` "
            "(or a backup you made yourself) and re-apply the patch you still need."
        )
        return 1

    if not TARGET.exists():
        print(f"not found: {TARGET}")
        return 1

    text = TARGET.read_text(encoding="utf-8")
    if MARKER in text:
        print("already patched - nothing to do")
        return 0
    if OLD not in text:
        print(
            "source no longer matches the known upstream code "
            "(line numbers or logic changed in a new release) - review by hand:\n"
            f"  {TARGET}"
        )
        return 1

    if args.check:
        print("patch needed")
        return 1

    TARGET.write_text(text.replace(OLD, NEW, 1), encoding="utf-8")
    print(f"patched: {TARGET}")
    print("restart DeepTutor (停止DeepTutor.cmd then the desktop shortcut) to load it")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())