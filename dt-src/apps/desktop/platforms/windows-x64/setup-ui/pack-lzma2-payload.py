"""Stream-pack a directory into a solid LZMA2-compressed LUCSAR01 installer payload.

Produces a raw LZMA2 stream (Python stdlib `lzma.FORMAT_RAW` + `FILTER_LZMA2`)
wrapping a deterministic `LUCSAR01` container whose files are grouped by file
extension for maximum cross-file LZMA2 dictionary reuse. Zero third-party tools
or user-side runtime dependencies are required.
"""

from __future__ import annotations

import argparse
from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor
import json
import lzma
import os
from pathlib import Path
import struct
import sys

ARCHIVE_MAGIC = b"LUCSAR01"
ARCHIVE_TRAILER = b"LEND"
FLAG_FILE = 0
FLAG_DIR = 1
MIN_DICT_SIZE = 64 * 1024
MAX_DICT_SIZE = 32 * 1024 * 1024
DEFAULT_BLOCK_SIZE = 64 * 1024 * 1024
DEFAULT_MAX_WORKERS = 4
CHUNK_SIZE = 256 * 1024

# Group related file formats together so LZMA2's solid dictionary exploits
# cross-file structural similarity (e.g. DLL/PYD/EXE code, Python/JS source, JSON).
_EXT_GROUP = {
    ".exe": 10,
    ".dll": 10,
    ".pyd": 10,
    ".so": 10,
    ".dylib": 10,
    ".node": 10,
    ".py": 20,
    ".pyi": 20,
    ".pyw": 20,
    ".js": 25,
    ".mjs": 25,
    ".cjs": 25,
    ".ts": 25,
    ".css": 26,
    ".html": 26,
    ".svg": 26,
    ".json": 30,
    ".yaml": 30,
    ".yml": 30,
    ".toml": 30,
    ".txt": 32,
    ".md": 32,
    ".rst": 32,
    ".csv": 32,
    ".pak": 40,
    ".dat": 40,
    ".bin": 40,
    ".pyc": 45,
    ".zip": 60,
    ".gz": 60,
    ".png": 65,
    ".jpg": 65,
    ".jpeg": 65,
    ".webp": 65,
    ".woff2": 65,
}


def _long_path(path_str: str) -> str:
    if os.name != "nt":
        return path_str
    abs_path = os.path.abspath(path_str)
    if abs_path.startswith("\\\\?\\"):
        return abs_path
    if len(abs_path) >= 240:
        if abs_path.startswith("\\\\"):
            return "\\\\?\\UNC\\" + abs_path[2:]
        return "\\\\?\\" + abs_path
    return abs_path


def _choose_dict_size(total_uncompressed: int, override: int | None) -> int:
    if override is not None:
        if override < 4096 or override > 128 * 1024 * 1024:
            raise ValueError(f"dict_size out of range: {override}")
        return override
    # Pick smallest power of two >= total_uncompressed, clamped to [64 KiB, 32 MiB].
    # Real ~600 MiB installers get the full 32 MiB solid window (only ~32 MiB RAM
    # to decompress in LucernSetup.exe), while tiny unit-test payloads stay 64 KiB.
    size = MIN_DICT_SIZE
    while size < total_uncompressed and size < MAX_DICT_SIZE:
        size <<= 1
    return min(size, MAX_DICT_SIZE)


def _file_sort_key(item: tuple[str, str, int]) -> tuple[int, str, str]:
    rel_path = item[0]
    ext = os.path.splitext(rel_path)[1].lower()
    group = _EXT_GROUP.get(ext, 50)
    return (group, ext, rel_path)


def collect_entries(
    source_dir: str, extra_files: list[tuple[str, str]]
) -> tuple[list[str], list[tuple[str, str, int]]]:
    root = os.path.abspath(source_dir)
    dirs: list[str] = []
    files: list[tuple[str, str, int]] = []
    seen_paths: set[str] = set()

    def walk_dir(cur_dir: str, rel_prefix: str) -> None:
        entries = sorted(os.scandir(_long_path(cur_dir)), key=lambda e: e.name)
        for entry in entries:
            child_abs = os.path.join(cur_dir, entry.name)
            rel = f"{rel_prefix}/{entry.name}" if rel_prefix else entry.name
            if entry.is_dir(follow_symlinks=False):
                dirs.append(rel)
                walk_dir(child_abs, rel)
            elif entry.is_file(follow_symlinks=False):
                st = entry.stat(follow_symlinks=False)
                seen_paths.add(rel.lower())
                files.append((rel, child_abs, st.st_size))

    walk_dir(root, "")

    for rel_raw, file_path in extra_files:
        rel = rel_raw.replace("\\", "/").lstrip("/")
        if rel.lower() in seen_paths:
            raise ValueError(f"Duplicate extra payload entry: {rel}")
        abs_extra = os.path.abspath(file_path)
        st = os.stat(_long_path(abs_extra))
        seen_paths.add(rel.lower())
        files.append((rel, abs_extra, st.st_size))

    dirs.sort()
    files.sort(key=_file_sort_key)
    return dirs, files


def _compress_lzma2_block(data: bytes, preset: int, dict_size: int) -> bytes:
    """Compress one independent raw LZMA2 block and strip its trailing 0x00 EOF marker.

    Each block begins with a dictionary+properties+state reset chunk (or 0x01 + resetMode>=2),
    so concatenating stripped blocks followed by a single 0x00 byte produces a strictly valid,
    deterministic raw LZMA2 stream decodable by both liblzma and LucernSetup.cs.
    """
    filters = [
        {
            "id": lzma.FILTER_LZMA2,
            "preset": preset,
            "dict_size": dict_size,
        }
    ]
    raw = lzma.compress(data, format=lzma.FORMAT_RAW, filters=filters)
    if len(raw) < 2 or raw[-1] != 0:
        raise RuntimeError("Unexpected raw LZMA2 block without 0x00 EOF marker")
    return raw[:-1]


def pack_lzma2_payload(
    source_dir: str,
    out_file: str,
    extra_files: list[tuple[str, str]],
    *,
    preset: int = 6,
    dict_size: int | None = None,
    block_size: int = DEFAULT_BLOCK_SIZE,
    workers: int | None = None,
) -> dict[str, int]:
    if block_size < 4096:
        raise ValueError(f"block_size too small: {block_size}")
    dirs, files = collect_entries(source_dir, extra_files)
    entry_count = len(dirs) + len(files)
    if entry_count <= 0:
        raise ValueError("Refusing to pack empty installer payload")

    # Compute exact uncompressed LUCSAR01 stream length before creating compressor.
    uncompressed_size = len(ARCHIVE_MAGIC) + 4 + len(ARCHIVE_TRAILER)
    encoded_dirs: list[bytes] = []
    for rel in dirs:
        path_bytes = rel.encode("utf-8")
        if not path_bytes or len(path_bytes) > 4096:
            raise ValueError(f"Invalid directory entry path length: {rel}")
        encoded_dirs.append(path_bytes)
        uncompressed_size += 1 + 2 + len(path_bytes) + 8

    encoded_files: list[tuple[bytes, str, int]] = []
    for rel, abs_path, size in files:
        path_bytes = rel.encode("utf-8")
        if not path_bytes or len(path_bytes) > 4096:
            raise ValueError(f"Invalid file entry path length: {rel}")
        encoded_files.append((path_bytes, abs_path, size))
        uncompressed_size += 1 + 2 + len(path_bytes) + 8 + size

    chosen_dict = _choose_dict_size(uncompressed_size, dict_size)
    if workers is None:
        effective_workers = min(DEFAULT_MAX_WORKERS, max(1, os.cpu_count() or 1))
    else:
        effective_workers = max(1, int(workers))
    use_parallel = effective_workers > 1 and uncompressed_size > block_size

    out_path = Path(out_file)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    compressed_size = 0
    written_raw = 0
    block_count = 0

    def stream_archive_bytes(feed_fn) -> None:
        feed_fn(ARCHIVE_MAGIC + struct.pack("<I", entry_count))
        for path_bytes in encoded_dirs:
            feed_fn(
                struct.pack("<BH", FLAG_DIR, len(path_bytes)) + path_bytes + struct.pack("<Q", 0)
            )
        for path_bytes, abs_path, size in encoded_files:
            feed_fn(
                struct.pack("<BH", FLAG_FILE, len(path_bytes))
                + path_bytes
                + struct.pack("<Q", size)
            )
            if size > 0:
                rem = size
                with open(_long_path(abs_path), "rb") as src_fh:
                    while rem > 0:
                        buf = src_fh.read(min(CHUNK_SIZE, rem))
                        if not buf:
                            raise IOError(f"Unexpected EOF while packing {abs_path}")
                        feed_fn(buf)
                        rem -= len(buf)
        feed_fn(ARCHIVE_TRAILER)

    with open(_long_path(str(out_path)), "wb") as out_fh:
        if use_parallel:
            pending_buf = bytearray()
            in_flight: deque[Future[bytes]] = deque()

            with ThreadPoolExecutor(max_workers=effective_workers) as pool:

                def drain_one() -> None:
                    nonlocal compressed_size
                    comp = in_flight.popleft().result()
                    out_fh.write(comp)
                    compressed_size += len(comp)

                def submit_block(raw_block: bytes) -> None:
                    nonlocal block_count
                    while len(in_flight) >= effective_workers:
                        drain_one()
                    in_flight.append(
                        pool.submit(_compress_lzma2_block, raw_block, preset, chosen_dict)
                    )
                    block_count += 1

                def feed_parallel(data: bytes) -> None:
                    nonlocal written_raw
                    written_raw += len(data)
                    pending_buf.extend(data)
                    while len(pending_buf) >= block_size:
                        raw_block = bytes(pending_buf[:block_size])
                        del pending_buf[:block_size]
                        submit_block(raw_block)

                stream_archive_bytes(feed_parallel)
                if pending_buf:
                    submit_block(bytes(pending_buf))
                    pending_buf.clear()
                while in_flight:
                    drain_one()

            out_fh.write(b"\x00")
            compressed_size += 1
        else:
            filters = [
                {
                    "id": lzma.FILTER_LZMA2,
                    "preset": preset,
                    "dict_size": chosen_dict,
                }
            ]
            compressor = lzma.LZMACompressor(format=lzma.FORMAT_RAW, filters=filters)
            block_count = 1
            effective_workers = 1

            def feed_single(data: bytes) -> None:
                nonlocal compressed_size, written_raw
                written_raw += len(data)
                chunk = compressor.compress(data)
                if chunk:
                    out_fh.write(chunk)
                    compressed_size += len(chunk)

            stream_archive_bytes(feed_single)
            tail = compressor.flush()
            if tail:
                out_fh.write(tail)
                compressed_size += len(tail)

    if written_raw != uncompressed_size:
        raise RuntimeError(
            f"Stream length mismatch: expected {uncompressed_size}, wrote {written_raw}"
        )

    return {
        "entryCount": entry_count,
        "dirCount": len(dirs),
        "fileCount": len(files),
        "dictSize": chosen_dict,
        "preset": preset,
        "blocks": block_count,
        "workers": effective_workers,
        "uncompressedSize": uncompressed_size,
        "compressedSize": compressed_size,
    }


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", required=True)
    parser.add_argument("--out-file", required=True)
    parser.add_argument("--meta-out", default="")
    parser.add_argument("--preset", type=int, default=6)
    parser.add_argument("--dict-size", type=int, default=None)
    parser.add_argument("--block-size", type=int, default=DEFAULT_BLOCK_SIZE)
    parser.add_argument("--workers", type=int, default=None)
    parser.add_argument("--extra", nargs=2, action="append", default=[], metavar=("ENTRY", "PATH"))
    args = parser.parse_args(argv)

    meta = pack_lzma2_payload(
        args.source_dir,
        args.out_file,
        [(e, p) for e, p in args.extra],
        preset=args.preset,
        dict_size=args.dict_size,
        block_size=args.block_size,
        workers=args.workers,
    )
    if args.meta_out:
        Path(args.meta_out).write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    else:
        print(json.dumps(meta))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
