"""Speed up DeepTutor knowledge-base indexing by embedding batches concurrently.

Background
----------
`EmbeddingClient.embed()` walks the text batches strictly sequentially
(`for start in range(...): await adapter.embed(batch)`).  With DashScope's
20-item cap a 400-page textbook becomes ~1000 serial round-trips; on the local
link each round-trip costs ~8-18 s, so embedding — not parsing — dominates
ingestion time (49 pages: 90 s MinerU vs 550 s embedding).

Fix
---
Run the provider batches through an `asyncio.gather` bounded by a semaphore.
Order is restored afterwards, validation still happens batch-by-batch in input
order, and the progress callback still reports monotonically.

Concurrency is configurable: `DEEPTUTOR_EMBED_CONCURRENCY` (default 4, 1 =
old behaviour).

Usage
-----
    python apply-parallel-embedding-patch.py [--home PATH] [--check] [--revert]

Idempotent. Re-run after every `pip install -U deeptutor` upgrade.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

MARKER = "        # DEEPTUTOR_PATCH: parallel_embedding"

START_ANCHOR = (
    "        total_batches = (len(texts) + batch_size - 1) // batch_size\n"
    "        for i, start in enumerate(range(0, len(texts), batch_size)):"
)
END_ANCHOR = (
    "\n        self.logger.debug(\n"
    '            f"Generated {len(all_embeddings)} embeddings using "'
)

NEW_BODY = r'''        total_batches = (len(texts) + batch_size - 1) // batch_size
        batches = [
            (i, start, texts[start : start + batch_size])
            for i, start in enumerate(range(0, len(texts), batch_size))
        ]
        # DEEPTUTOR_PATCH: parallel_embedding
        concurrency = _embed_concurrency(total_batches)
        semaphore = asyncio.Semaphore(concurrency)

        async def _embed_batch(i: int, start: int, batch: List[str]):
            request = EmbeddingRequest(
                texts=batch,
                model=self.config.model,
                dimensions=self.config.dim or None,
                input_type=role,
            )
            async with semaphore:
                try:
                    await self._wait_for_request_slot()
                    response = await self.adapter.embed(request)
                except Exception as exc:
                    import traceback

                    first_chunk_chars = len(batch[0]) if batch else 0
                    longest_chunk_chars = max((len(t) for t in batch), default=0)
                    self.logger.error(
                        f"Embedding batch failed "
                        f"(binding={self.config.binding}, model={self.config.model}, "
                        f"batch_index={i + 1}/{total_batches}, batch_items={len(batch)}, "
                        f"first_chunk_chars={first_chunk_chars}, "
                        f"longest_chunk_chars={longest_chunk_chars}): {exc}\n"
                        f"{traceback.format_exc()}"
                    )
                    raise
            return i, start, batch, response

        tasks = [asyncio.create_task(_embed_batch(*item)) for item in batches]
        try:
            gathered = await asyncio.gather(*tasks)
        except BaseException:
            # A failed batch must not leave the remaining ones burning GPU VRAM
            # or paid API quota. Cancel what has not started, then drain so no
            # task outlives this call (and no warning is emitted at loop close).
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            raise

        completed = 0
        for i, start, batch, response in sorted(gathered, key=lambda item: item[0]):
            validated = validate_embedding_batch(
                response.embeddings,
                expected_count=len(batch),
                binding=self.config.binding,
                model=self.config.model,
                batch_index=i + 1,
                total_batches=total_batches,
                start_index=start,
            )
            batch_dim = len(validated[0]) if validated else 0
            if expected_dim is None:
                expected_dim = batch_dim
            elif batch_dim != expected_dim:
                raise ValueError(
                    "Embedding provider returned inconsistent vector dimensions "
                    f"across batches (binding={self.config.binding}, "
                    f"model={self.config.model}): expected {expected_dim}, "
                    f"got {batch_dim} in batch {i + 1}/{total_batches}. "
                    "Use a single embedding model/dimension and re-index the knowledge base."
                )

            all_embeddings.extend(validated)
            # Progress advances only after the batch validated: a batch that
            # returns the wrong dimension must not be counted as done.
            completed += 1
            if progress_callback:
                try:
                    progress_callback(completed, total_batches)
                except Exception as exc:
                    self.logger.warning(
                        f"Embedding progress callback failed "
                        f"(batch {completed}/{total_batches}): {exc}",
                        exc_info=True,
                    )

'''

IMPORT_ANCHOR = (
    "from contextlib import asynccontextmanager\n"
    "import logging\n"
    "import threading\n"
)
IMPORT_PATCHED = (
    "from contextlib import asynccontextmanager\n"
    "import asyncio\n"
    "import logging\n"
    "import os\n"
    "import threading\n"
)

HELPER = '''
def _embed_concurrency(total_batches: int) -> int:
    """Provider-batch concurrency (DEEPTUTOR_PATCH: parallel_embedding)."""
    raw = os.getenv("DEEPTUTOR_EMBED_CONCURRENCY", "4").strip() or "4"
    try:
        value = int(raw)
    except ValueError:
        value = 4
    return max(1, min(value, max(1, total_batches)))
'''


def locate_client(home: Path) -> Path:
    candidates = sorted(home.glob(".venv/Lib/site-packages/deeptutor/services/embedding/client.py"))
    candidates += sorted(home.glob(".venv/lib/*/site-packages/deeptutor/services/embedding/client.py"))
    if not candidates:
        raise SystemExit(f"embedding client.py not found under {home}")
    return candidates[0]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--revert", action="store_true")
    args = parser.parse_args(argv)

    target = locate_client(args.home)
    backup = target.with_suffix(".py.orig")
    text = target.read_text(encoding="utf-8")
    patched = MARKER in text

    if args.check:
        print(f"{target}\n  parallel-embedding patch: {'applied' if patched else 'NOT applied'}")
        return 0 if patched else 1

    if args.revert:
        if not backup.is_file():
            raise SystemExit(f"no backup at {backup}")
        shutil.copyfile(backup, target)
        print(f"reverted {target} from {backup.name}")
        return 0

    if patched:
        print("already patched — nothing to do")
        return 0

    if START_ANCHOR not in text or END_ANCHOR not in text:
        raise SystemExit("unexpected client.py layout (upstream changed); aborting")

    head, rest = text.split(START_ANCHOR, 1)
    _old_body, tail = rest.split(END_ANCHOR, 1)
    new_text = head + NEW_BODY + END_ANCHOR + tail

    # asyncio/os are required by the new body.
    if "import os\n" not in new_text.split("class ")[0]:
        if IMPORT_ANCHOR not in new_text:
            raise SystemExit("unexpected import block; aborting")
        new_text = new_text.replace(IMPORT_ANCHOR, IMPORT_PATCHED, 1)

    # Insert the concurrency helper once, before the first class definition.
    if "_embed_concurrency(" not in new_text.split("class ")[0]:
        marker = "class "
        index = new_text.index(marker)
        new_text = new_text[:index] + HELPER.strip("\n") + "\n\n\n" + new_text[index:]

    if not backup.is_file():
        shutil.copyfile(target, backup)
        print(f"backup  -> {backup.name}")

    target.write_text(new_text, encoding="utf-8")
    print(f"patched -> {target}")
    print("restart DeepTutor; tune with DEEPTUTOR_EMBED_CONCURRENCY (default 4)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
