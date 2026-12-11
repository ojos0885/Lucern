"""Remove the O(images x blocks) rescans from `collect_visual_assets`.

Symptom
-------
Indexing a 706-page book ("MIT微积分.pdf", 2742 extracted figures) sat in
`phase=parsing` for over an hour with the backend pinned to one core, long
after MinerU had finished (`Processed 706/706 pages`) and the document status
had already flipped to `parsed`.  py-spy on the backend showed the hot thread
alternating between

    realpath -> resolve -> _block_details   -> collect_visual_assets
    realpath -> resolve -> collect_visual_assets

Root cause
----------
The function walks the entire block list before, once for `_block_details` and
again for the inline `matching = [...]` comprehension that only wants the
block belonging to the current image.  Both compare

    Path(raw).resolve() == path.resolve()

so a textbook with N images and M parser blocks costs O(N x M) realpath()
calls: 2742 x tens of thousands of block entries here.  A one-page paper never
notices, which is why the shape survived upstream.

Fix
---
Build one path -> block-position index up front (`_block_index`), then answer
both questions with a dict lookup.  Per-image detail tuples are produced by
`_details_for_block()`, which is the old `_block_details()` body parameterised
by position, so caption/context/page/bbox/locator semantics (including the
neighbour-text fallback and the `blocks.json#/i` locator) are unchanged.
`_block_details()` itself is kept for any other caller, implemented on top of
the same index.

Patch hygiene
-------------
* ``--check`` is strictly read-only.
* ``--revert`` applies the inverse edit instead of restoring a ``.orig`` file.
* Original newline style and byte layout are preserved on write.
* No backup files are created.

Usage
-----
    python apply-visual-asset-index-patch.py [--home PATH] [--check] [--revert]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

MARKER = "DEEPTUTOR_PATCH: visual_asset_index"

TARGET_REL = "deeptutor/services/rag/visual_assets.py"

ORIGINAL_IMPORTS = '''from dataclasses import dataclass
'''

PATCHED_IMPORTS = '''import ntpath
from dataclasses import dataclass
'''

ORIGINAL_HEADER = '''def _block_details(
    blocks: list[dict[str, Any]] | None, asset: Path
) -> tuple[str, str, int | None, int | None, list[float] | None, str]:
    if not blocks:
        return "", "", None, None, None, ""
    for index, block in enumerate(blocks):
        if not isinstance(block, dict):
            continue
        raw = str(block.get("img_path") or block.get("path") or "")
        if not raw or Path(raw).resolve() != asset.resolve():
            continue
'''

PATCHED_HEADER = '''def _details_for_block(
    blocks: list[dict[str, Any]], index: int
) -> tuple[str, str, int | None, int | None, list[float] | None, str]:
    # DEEPTUTOR_PATCH: visual_asset_index
    block = blocks[index]
    if not isinstance(block, dict):
        return "", "", None, None, None, ""
'''

ORIGINAL_BODY = '''        caption = _text(
            block.get("caption")
            or block.get("image_caption")
            or block.get("chart_caption")
            or block.get("table_caption")
            or block.get("captions")
        )
        context = _text(block.get("text") or block.get("content"))
        if not context:
            neighbors = blocks[max(0, index - 1) : index] + blocks[index + 1 : index + 2]
            context = " ".join(
                _text(item.get("text") or item.get("content"))
                for item in neighbors
                if isinstance(item, dict)
            ).strip()
        has_page_index = block.get("page_idx") is not None
        page_raw = block.get("page_idx") if has_page_index else block.get("page")
        try:
            page_value = int(page_raw) if page_raw is not None else None
        except (ValueError, TypeError):
            page_value = None
        page_index = page_value if has_page_index else None
        page_number = (
            (page_value + 1 if has_page_index else page_value) if page_value is not None else None
        )
        raw_bbox = block.get("bbox")
        try:
            bbox = (
                [float(value) for value in raw_bbox[:4]]
                if isinstance(raw_bbox, (list, tuple)) and len(raw_bbox) >= 4
                else None
            )
        except (ValueError, TypeError):
            bbox = None
        return caption[:500], context[:500], page_index, page_number, bbox, f"blocks.json#/{index}"
    return "", "", None, None, None, ""
'''

PATCHED_BODY = '''    caption = _text(
        block.get("caption")
        or block.get("image_caption")
        or block.get("chart_caption")
        or block.get("table_caption")
        or block.get("captions")
    )
    context = _text(block.get("text") or block.get("content"))
    if not context:
        neighbors = blocks[max(0, index - 1) : index] + blocks[index + 1 : index + 2]
        context = " ".join(
            _text(item.get("text") or item.get("content"))
            for item in neighbors
            if isinstance(item, dict)
        ).strip()
    has_page_index = block.get("page_idx") is not None
    page_raw = block.get("page_idx") if has_page_index else block.get("page")
    try:
        page_value = int(page_raw) if page_raw is not None else None
    except (ValueError, TypeError):
        page_value = None
    page_index = page_value if has_page_index else None
    page_number = (
        (page_value + 1 if has_page_index else page_value) if page_value is not None else None
    )
    raw_bbox = block.get("bbox")
    try:
        bbox = (
            [float(value) for value in raw_bbox[:4]]
            if isinstance(raw_bbox, (list, tuple)) and len(raw_bbox) >= 4
            else None
        )
    except (ValueError, TypeError):
        bbox = None
    return caption[:500], context[:500], page_index, page_number, bbox, f"blocks.json#/{index}"

def _asset_key(asset: Path) -> str:
    """Absolute, case-folded identity for a parser asset path."""
    return ntpath.normcase(ntpath.realpath(str(asset)))


def _block_index(blocks: list[dict[str, Any]] | None) -> dict[str, int]:
    """Map asset path -> block position, resolving every block path once."""
    index: dict[str, int] = {}
    if not blocks:
        return index
    for position, block in enumerate(blocks):
        if not isinstance(block, dict):
            continue
        raw = str(block.get("img_path") or block.get("path") or "")
        if not raw:
            continue
        try:
            index[_asset_key(Path(raw))] = position
        except OSError:
            continue
    return index


def _block_details(
    blocks: list[dict[str, Any]] | None, asset: Path
) -> tuple[str, str, int | None, int | None, list[float] | None, str]:
    if not blocks:
        return "", "", None, None, None, ""
    position = _block_index(blocks).get(_asset_key(asset))
    if position is None:
        return "", "", None, None, None, ""
    return _details_for_block(blocks, position)

'''

ORIGINAL_LOOP = '''    candidates: list[VisualAssetCandidate] = []
    for path in sorted(asset_dir.iterdir()):
'''

PATCHED_LOOP = '''    candidates: list[VisualAssetCandidate] = []
    # DEEPTUTOR_PATCH: visual_asset_index
    block_index = _block_index(parsed.blocks)
    for path in sorted(asset_dir.iterdir()):
'''

ORIGINAL_CALL = '''        caption, context, page_index, page_number, bbox, locator = _block_details(
            parsed.blocks, path
        )
'''

PATCHED_CALL = '''        position = block_index.get(_asset_key(path))
        if position is None:
            caption, context, page_index, page_number, bbox, locator = (
                "",
                "",
                None,
                None,
                None,
                "",
            )
        else:
            caption, context, page_index, page_number, bbox, locator = _details_for_block(
                parsed.blocks, position
            )
'''

ORIGINAL_MATCHING = '''        matching = [
            block
            for block in (parsed.blocks or [])
            if isinstance(block, dict)
            and str(block.get("img_path") or block.get("path") or "")
            and Path(str(block.get("img_path") or block.get("path"))).resolve() == path.resolve()
        ]
        if matching:
            block = matching[0]
            record.update(
'''

PATCHED_MATCHING = '''        block = parsed.blocks[position] if position is not None else None
        if isinstance(block, dict):
            record.update(
'''

EDITS = (
    (ORIGINAL_IMPORTS, PATCHED_IMPORTS),
    (ORIGINAL_HEADER, PATCHED_HEADER),
    (ORIGINAL_BODY, PATCHED_BODY),
    (ORIGINAL_LOOP, PATCHED_LOOP),
    (ORIGINAL_CALL, PATCHED_CALL),
    (ORIGINAL_MATCHING, PATCHED_MATCHING),
)


def find(home: Path, rel: str) -> Path:
    for pattern in (f".venv/Lib/site-packages/{rel}", f".venv/lib/*/site-packages/{rel}"):
        hits = sorted(home.glob(pattern))
        if hits:
            return hits[0]
    raise SystemExit(f"{rel} not found under {home}")


def read_source(path: Path) -> tuple[str, str]:
    """Return (text normalised to LF, newline style to restore on write)."""
    with path.open(encoding="utf-8", newline="") as handle:
        raw = handle.read()
    crlf = chr(13) + chr(10)
    style = crlf if crlf in raw else chr(10)
    return raw.replace(crlf, chr(10)), style


def write_source(path: Path, text: str, style: str) -> None:
    # newline="" keeps the byte layout stable: LF never becomes CRLF on Windows.
    payload = text.replace(chr(10), style)
    with path.open("w", encoding="utf-8", newline="") as handle:
        handle.write(payload)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--check", action="store_true", help="report status only (read-only)")
    parser.add_argument("--revert", action="store_true", help="undo only this patch's edits")
    args = parser.parse_args(argv)

    path = find(args.home, TARGET_REL)
    text, style = read_source(path)
    applied = MARKER in text

    if args.check:
        print(f"apply-visual-asset-index: {'applied' if applied else 'not applied'}")
        return 0 if applied else 1

    if args.revert:
        if not applied:
            print("not applied — nothing to revert")
            return 0
        for original, patched in reversed(EDITS):
            if patched not in text:
                print(f"warning: fragment not found while reverting in {path}")
                continue
            text = text.replace(patched, original, 1)
        write_source(path, text, style)
        print(f"reverted {path}")
        return 0

    if applied:
        print("already patched — nothing to do")
        return 0

    for original, _patched in EDITS:
        if original not in text:
            print(f"unexpected layout in {path} (upstream changed); aborting")
            return 1

    for original, patched in EDITS:
        text = text.replace(original, patched, 1)
    write_source(path, text, style)
    print(f"patched -> {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
