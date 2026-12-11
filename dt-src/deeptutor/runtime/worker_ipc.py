"""Bounded, authenticated JSON frames for an anonymous parent/worker pipe."""

import hashlib
import hmac
import json
import struct
from typing import BinaryIO

KEY_SIZE = 32
MAX_PAYLOAD = 64 * 1024 * 1024
_HEADER = struct.Struct(">I32s")


def encode(key: bytes, value: object, channel: bytes) -> bytes:
    payload = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
    if len(payload) > MAX_PAYLOAD:
        raise ValueError("Isolated worker payload exceeds the allowed size")
    mac = hmac.new(key, channel, hashlib.sha256)
    mac.update(payload)
    return _HEADER.pack(len(payload), mac.digest()) + payload


def _read_exact(stream: BinaryIO, count: int) -> bytes:
    data = bytearray()
    while len(data) < count:
        block = stream.read(count - len(data))
        if not block:
            raise ValueError("Incomplete isolated worker frame")
        data.extend(block)
    return bytes(data)


def decode(key: bytes, stream: BinaryIO, channel: bytes) -> object:
    size, expected = _HEADER.unpack(_read_exact(stream, _HEADER.size))
    if size > MAX_PAYLOAD:
        raise ValueError("Isolated worker payload exceeds the allowed size")
    payload = _read_exact(stream, size)
    mac = hmac.new(key, channel, hashlib.sha256)
    mac.update(payload)
    if not hmac.compare_digest(mac.digest(), expected) or stream.read(1):
        raise ValueError("Invalid isolated worker frame")
    return json.loads(payload)
