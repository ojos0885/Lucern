"""Make DeepTutor's cross-encoder reranker use the GPU when torch reports one.

Background
----------
Reranking was the hottest stage of a query: 30 candidates cost ~7 s on this
laptop CPU, so a "warm" 8 s search was almost entirely reranking (index load
~0.05 s, BM25 ~0.05 s).

Note on the root cause: `sentence_transformers.CrossEncoder(model_name)` does
*not* hard-default to CPU — it auto-detects CUDA.  The original 7 s figure came
from the CPU-only torch wheel (`torch 2.14.1+cpu`) that was installed at the
time.  What this patch adds is therefore: explicit device selection,
`DEEPTUTOR_RERANK_DEVICE` override, fp16, and a *real* CPU fallback (previously
the fallback re-detected CUDA and retried the failing device).

Measured effect on this machine (RTX 4060 Laptop, bge-reranker-v2-m3):
    50 pairs CPU 27.7 s -> GPU fp32 4.3 s -> GPU fp16 2.44 s.

Usage
-----
    python apply-reranker-gpu-patch.py [--home PATH] [--check] [--revert]

Idempotent. Re-run after every `pip install -U deeptutor` upgrade.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

ORIGINAL = '''def _load_cross_encoder(model_name: str) -> Any:
    """Load a SentenceTransformers cross-encoder lazily."""
    from sentence_transformers import CrossEncoder

    return CrossEncoder(model_name)
'''

PATCHED = '''def _load_cross_encoder(model_name: str) -> Any:
    """Load a SentenceTransformers cross-encoder lazily."""
    from sentence_transformers import CrossEncoder

    # DEEPTUTOR_PATCH: rerank_gpu
    # CrossEncoder() defaults to CPU; a 30-candidate rerank then costs seconds.
    device = os.getenv("DEEPTUTOR_RERANK_DEVICE", "").strip()
    if not device:
        try:
            import torch

            device = "cuda" if torch.cuda.is_available() else "cpu"
        except Exception:
            device = "cpu"
    try:
        model = CrossEncoder(model_name, device=device)
    except Exception as exc:
        # Explicit cpu: CrossEncoder() with no device re-detects CUDA and would
        # retry the very device that just failed (OOM / driver error).
        try:
            import logging

            logging.getLogger(__name__).warning(
                "reranker device %s failed (%s); falling back to CPU", device, exc
            )
        except Exception:  # pragma: no cover - logging must never mask the fallback
            pass
        return CrossEncoder(model_name, device="cpu")

    # bge-reranker-v2-m3 is fp32 by default: 30 candidates over 1024-token
    # chunks cost ~4.3 s on a 4060. fp16 drops that to ~1.15 s with the same
    # ranking order. DEEPTUTOR_RERANK_FP16=0 restores fp32.
    if device.startswith("cuda") and os.getenv("DEEPTUTOR_RERANK_FP16", "1").strip() != "0":
        try:
            model.model.half()
        except Exception:
            pass
    return model
'''

IMPORT_ORIGINAL = "from collections import OrderedDict\nimport logging\n"
IMPORT_PATCHED = "from collections import OrderedDict\nimport logging\nimport os\n"


def locate_rerank(home: Path) -> Path:
    candidates = sorted(
        home.glob(".venv/Lib/site-packages/deeptutor/services/rag/pipelines/llamaindex/rerank.py")
    )
    candidates += sorted(
        home.glob(".venv/lib/*/site-packages/deeptutor/services/rag/pipelines/llamaindex/rerank.py")
    )
    if not candidates:
        raise SystemExit(f"rerank.py not found under {home}")
    return candidates[0]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--revert", action="store_true")
    args = parser.parse_args(argv)

    target = locate_rerank(args.home)
    backup = target.with_suffix(".py.orig")
    text = target.read_text(encoding="utf-8")
    patched = "DEEPTUTOR_PATCH: rerank_gpu" in text

    if args.check:
        print(f"{target}\n  reranker-gpu patch: {'applied' if patched else 'NOT applied'}")
        return 0 if patched else 1

    if args.revert:
        # Inverse edit, not a whole-file restore: rerank.py also carries the
        # truncation patch, and restoring a shared .orig would undo both.
        if not patched:
            print("not applied — nothing to revert")
            return 0
        reverted = text.replace(PATCHED, ORIGINAL, 1)
        if IMPORT_PATCHED in reverted:
            reverted = reverted.replace(IMPORT_PATCHED, IMPORT_ORIGINAL, 1)
        target.write_text(reverted, encoding="utf-8")
        print(f"reverted {target.name} (rerank_gpu edit removed)")
        return 0

    if patched:
        print("already patched — nothing to do")
        return 0

    if ORIGINAL not in text:
        raise SystemExit("unexpected rerank.py layout (upstream changed); aborting")

    backup = target.with_name(target.name + ".orig-rerank_gpu")
    if not backup.is_file():
        shutil.copyfile(target, backup)
        print(f"backup  -> {backup.name}")

    new_text = text.replace(ORIGINAL, PATCHED, 1)
    if IMPORT_ORIGINAL in new_text:
        new_text = new_text.replace(IMPORT_ORIGINAL, IMPORT_PATCHED, 1)
    target.write_text(new_text, encoding="utf-8")
    print(f"patched -> {target}")
    print("restart DeepTutor for it to take effect")
    return 0


if __name__ == "__main__":
    sys.exit(main())
