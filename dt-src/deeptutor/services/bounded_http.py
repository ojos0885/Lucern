"""Bound metadata reads before retaining or inflating the response body.

Call inside the owner's ``client.stream`` context so rejection, cancellation
and timeout also close the response. This helper does not choose routes, add
credentials, retry, interpret status codes or write model usage.
"""

from __future__ import annotations

import zlib

import httpx


class MetadataReadError(ValueError):
    """The response cannot be safely used as complete metadata."""


async def read_metadata_bytes(
    response: httpx.Response, *, max_wire_bytes: int, max_decoded_bytes: int
) -> bytes:
    encoding = response.headers.get("content-encoding", "identity").strip().lower()
    if encoding not in {"identity", "gzip"}:
        raise MetadataReadError("Unsupported metadata encoding")
    declared = response.headers.get("content-length")
    if declared is not None:
        declared = declared.strip()
        if not declared.isascii() or not declared.isdecimal() or len(declared) > 20:
            raise MetadataReadError("Invalid metadata length")
        limit = min(max_wire_bytes, max_decoded_bytes) if encoding == "identity" else max_wire_bytes
        if int(declared) > limit:
            raise MetadataReadError("Metadata response too large")

    body = bytearray()
    wire_bytes = 0
    decoder = zlib.decompressobj(16 + zlib.MAX_WBITS) if encoding == "gzip" else None
    try:
        async for piece in response.aiter_raw():
            wire_bytes += len(piece)
            if wire_bytes > max_wire_bytes:
                raise MetadataReadError("Metadata transfer too large")
            if decoder:
                # Bound allocation inside zlib, including highly compressed
                # input. Never decompress the full body before checking size.
                decoded = decoder.decompress(piece, max_decoded_bytes - len(body) + 1)
            else:
                decoded = piece
            if len(body) + len(decoded) > max_decoded_bytes:
                raise MetadataReadError("Metadata body too large")
            body.extend(decoded)
            if decoder and (decoder.unconsumed_tail or decoder.unused_data):
                raise MetadataReadError("Unexpected trailing compressed metadata")
        if decoder and not decoder.eof:
            raise MetadataReadError("Incomplete compressed metadata")
    except zlib.error as exc:
        raise MetadataReadError("Invalid compressed metadata") from exc
    return bytes(body)
