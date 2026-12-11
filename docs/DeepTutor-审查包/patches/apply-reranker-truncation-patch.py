"""Truncate the cross-encoder reranker to 512 tokens and batch its predict call.

Why
---
`BAAI/bge-reranker-v2-m3` ships with ``max_length=8192``. Pair scoring pads every
batch to the longest pair, so a single long chunk silently made the whole rerank
call 3-4x slower. Chunks are ~700-900 characters, so 512 tokens keeps the ranking
stable while cutting the cost.

Apply / revert
--------------
    python patches/apply-reranker-truncation-patch.py --check
    python patches/apply-reranker-truncation-patch.py
    python patches/apply-reranker-truncation-patch.py --revert

The patch is idempotent (marker ``DEEPTUTOR_PATCH: rerank_truncation``) and its
revert is an *inverse edit*: patched text back to original text.  ``rerank.py``
is shared with the GPU patch, so restoring a whole-file ``.orig`` snapshot would
silently roll back the other patch as well (covered by tests 08/26).
"""

from __future__ import annotations

import os
import argparse
import shutil
from pathlib import Path


def _home_root() -> Path:
    """Install root: DEEPTUTOR_HOME when set, else the directory above patches/."""
    override = os.environ.get("DEEPTUTOR_HOME")
    return Path(override).resolve() if override else Path(__file__).resolve().parents[1]


TARGET = (
    _home_root()
    / ".venv/Lib/site-packages/deeptutor/services/rag/pipelines/llamaindex/rerank.py"
)
BACKUP = TARGET.with_suffix(".py.orig")
MARKER = "DEEPTUTOR_PATCH: rerank_truncation"

LOAD_ANCHOR = """    if device.startswith("cuda") and os.getenv("DEEPTUTOR_RERANK_FP16", "1").strip() != "0":
        try:
            model.model.half()
        except Exception:
            pass
    return model"""

LOAD_PATCHED = """    if device.startswith("cuda") and os.getenv("DEEPTUTOR_RERANK_FP16", "1").strip() != "0":
        try:
            model.model.half()
        except Exception:
            pass
    # DEEPTUTOR_PATCH: rerank_truncation
    try:
        model.max_length = int(os.getenv("DEEPTUTOR_RERANK_MAX_LENGTH", "512"))
    except (TypeError, ValueError):
        pass
    return model"""

PREDICT_ANCHOR = """        raw_scores = model.predict(pairs, activation_fct=_identity_logits)"""

PREDICT_PATCHED = """        # DEEPTUTOR_PATCH: rerank_truncation
        raw_scores = model.predict(
            pairs,
            batch_size=max(1, int(os.getenv("DEEPTUTOR_RERANK_BATCH", "32"))),
            activation_fct=_identity_logits,
        )"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="report status only")
    parser.add_argument("--revert", action="store_true", help="undo only this patch's edits")
    args = parser.parse_args()

    if not TARGET.exists():
        print(f"target missing: {TARGET}")
        return 1
    source = TARGET.read_text(encoding="utf-8")
    applied = MARKER in source

    if args.check:
        print(f"apply-reranker-truncation: {'applied' if applied else 'not applied'}")
        if BACKUP.exists():
            print(f"backup: {BACKUP}")
        return 0

    if args.revert:
        if not applied:
            print("not applied — nothing to revert")
            return 0
        # Inverse edit: this file is shared with the reranker-GPU patch.
        reverted = source.replace(PREDICT_PATCHED, PREDICT_ANCHOR, 1)
        reverted = reverted.replace(LOAD_PATCHED, LOAD_ANCHOR, 1)
        TARGET.write_text(reverted, encoding="utf-8")
        print(f"reverted {TARGET.name} (rerank_truncation edit removed)")
        return 0

    if applied:
        print("already patched")
        return 0

    backup_path = TARGET.with_name(TARGET.name + ".orig-rerank_truncation")
    if not backup_path.exists():
        shutil.copy2(TARGET, backup_path)
        print(f"backup -> {backup_path.name}")

    if LOAD_ANCHOR not in source:
        print("load anchor not found; the upstream file changed, review manually")
        return 1
    source = source.replace(LOAD_ANCHOR, LOAD_PATCHED, 1)

    if PREDICT_ANCHOR not in source:
        print("predict anchor not found; the upstream file changed, review manually")
        return 1
    source = source.replace(PREDICT_ANCHOR, PREDICT_PATCHED, 1)

    TARGET.write_text(source, encoding="utf-8")
    print("patched:", TARGET)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())