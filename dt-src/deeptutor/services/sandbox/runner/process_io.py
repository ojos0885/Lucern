"""Bound child pipe memory while retaining the start and end of each stream."""

import asyncio


async def capture_limited(
    stream: asyncio.StreamReader | None,
    max_chars: int,
) -> bytes:
    """Drain a process stream while retaining bounded head and tail samples."""
    if stream is None:
        return b""
    if max_chars <= 0:
        while await stream.read(64 * 1024):
            pass
        return b""

    head = bytearray()
    tail = bytearray()
    total_bytes = 0
    while True:
        chunk = await stream.read(64 * 1024)
        if not chunk:
            break
        total_bytes += len(chunk)
        head.extend(chunk[: max_chars - len(head)])
        tail.extend(chunk)
        if len(tail) > max_chars - max_chars // 2:
            del tail[: len(tail) - (max_chars - max_chars // 2)]

    if total_bytes <= max_chars:
        return bytes(head)

    prefix_size = max_chars // 2
    suffix_size = max_chars - prefix_size
    prefix = head[:prefix_size]
    suffix = tail[-suffix_size:] if suffix_size else bytearray()
    dropped = total_bytes - len(prefix) - len(suffix)
    marker = f"\n\n... ({dropped:,} bytes truncated) ...\n\n".encode()
    return bytes(prefix) + marker + bytes(suffix)
