"""AES-256-GCM Encrypted Sync Pack Codec (`.lucern-sync`) (R91 · RT-05).

Cryptographic design:
- Envelope format:
    MAGIC (8 bytes: `LUCERN2\\x00`)
  + SALT  (16 random bytes)
  + NONCE (12 random bytes)
  + CIPHERTEXT + 16-byte GCM Auth Tag
- Key derivation: PBKDF2-HMAC-SHA256 with 210,000 iterations (OWASP 2024+ bar).
- Compression: zlib level 6 over UTF-8 canonical JSON prior to authenticated
  encryption with a version-specific authenticated header.
- Lazy imports keep `cryptography` out of cold API startup memory.
"""

from __future__ import annotations

import json
import os
from typing import Any
import zlib

SYNC_PACK_MAGIC = b"LUCERN2\x00"
SYNC_PACK_AAD = b"lucern.sync.v2"
_LEGACY_HEADERS = {b"LUCERN1\x00": b"lucern-sync-v1"}
SALT_LEN = 16
NONCE_LEN = 12
PBKDF2_ITERATIONS = 210_000
MAX_DECOMPRESSED_BYTES = 64 * 1024 * 1024  # 64 MB decompression-bomb cap


def _derive_key(passphrase: str, salt: bytes) -> bytes:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

    pw = (passphrase or "").encode("utf-8")
    if len(pw) < 6:
        raise ValueError("Sync passphrase must be at least 6 characters.")
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=PBKDF2_ITERATIONS,
    )
    return kdf.derive(pw)


def encrypt_sync_pack(payload: dict[str, Any], passphrase: str) -> bytes:
    """Serialize, compress, and encrypt a 4-stream sync payload into a `.lucern-sync` binary blob."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    raw_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    compressed = zlib.compress(raw_json, level=6)
    salt = os.urandom(SALT_LEN)
    nonce = os.urandom(NONCE_LEN)
    key = _derive_key(passphrase, salt)
    ciphertext = AESGCM(key).encrypt(nonce, compressed, SYNC_PACK_AAD)
    return SYNC_PACK_MAGIC + salt + nonce + ciphertext


def decrypt_sync_pack(blob: bytes, passphrase: str) -> dict[str, Any]:
    """Authenticate, decrypt, and inflate a `.lucern-sync` pack (rejects tampering or wrong passphrase)."""
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    min_len = len(SYNC_PACK_MAGIC) + SALT_LEN + NONCE_LEN + 17
    if not isinstance(blob, (bytes, bytearray)) or len(blob) < min_len:
        raise ValueError("Invalid or truncated .lucern-sync pack.")
    header = bytes(blob[: len(SYNC_PACK_MAGIC)])
    aad = SYNC_PACK_AAD if header == SYNC_PACK_MAGIC else _LEGACY_HEADERS.get(header)
    if aad is None:
        raise ValueError("Unsupported sync pack magic header.")

    pos = len(SYNC_PACK_MAGIC)
    salt = bytes(blob[pos : pos + SALT_LEN])
    pos += SALT_LEN
    nonce = bytes(blob[pos : pos + NONCE_LEN])
    pos += NONCE_LEN
    ciphertext = bytes(blob[pos:])

    key = _derive_key(passphrase, salt)
    try:
        compressed = AESGCM(key).decrypt(nonce, ciphertext, aad)
    except InvalidTag as exc:
        raise ValueError("Invalid sync passphrase or tampered encrypted pack.") from exc

    # Bounded inflation to defeat zip-bomb payloads even if authenticated.
    decomp = zlib.decompressobj()
    inflated = decomp.decompress(compressed, MAX_DECOMPRESSED_BYTES + 1)
    if len(inflated) > MAX_DECOMPRESSED_BYTES or not decomp.eof:
        raise ValueError("Encrypted sync pack exceeds maximum decompressed size.")
    try:
        parsed = json.loads(inflated.decode("utf-8"))
    except ValueError as exc:
        raise ValueError("Decrypted sync pack contains invalid JSON.") from exc
    if not isinstance(parsed, dict):
        raise ValueError("Decrypted sync pack root must be a JSON object.")
    return parsed
