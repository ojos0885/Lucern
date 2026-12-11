#!/usr/bin/env python3
"""Patch: stop paying the TLS-context cost on every embedding request.

Why
---
`deeptutor/services/embedding/adapters/openai_compatible.py` builds a brand new
`httpx.AsyncClient` for every embedding call. Constructing that client makes
httpx build a fresh `ssl.SSLContext` and load every CA certificate into it.
Measured on this machine (Windows, Python 3.13): **~0.80 s per client creation**,
while the actual HTTP round-trip to a local embedding server is ~0.05 s. Every
query embedding and every ingestion batch paid that tax.

Two cheap fixes, both local to the adapter:

1. Plain-``http://`` endpoints (the local embedding microservice) need no TLS at
   all — pass ``verify=False``; httpx then skips context creation entirely.
2. For ``https://`` endpoints, reuse one process-wide context instead of
   rebuilding it per call.

The patch is idempotent and reversible:
    python patches/apply-httpx-shared-ssl-patch.py --check|--revert
"""

from __future__ import annotations

import os
import argparse
import shutil
import sys
from pathlib import Path


def _home_root() -> Path:
    """Install root: DEEPTUTOR_HOME when set, else the directory above patches/."""
    override = os.environ.get("DEEPTUTOR_HOME")
    return Path(override).resolve() if override else Path(__file__).resolve().parents[1]


HOME = _home_root()
TARGET = (
    HOME
    / ".venv/Lib/site-packages/deeptutor/services/embedding/adapters/openai_compatible.py"
)
BACKUP = TARGET.with_suffix(".py.orig")

SFX = "DEEPTUTOR_PATCH_SSL_CTX"

HELPER = f'''# {SFX}: reuse one TLS context instead of rebuilding it for every request.
_SSL_CONTEXT_LOCK = threading.Lock()
_SSL_CONTEXT: Any = None


def _shared_ssl_context() -> Any:
    """Process-wide TLS context (built once, reused by every AsyncClient)."""
    global _SSL_CONTEXT
    if _SSL_CONTEXT is None:
        with _SSL_CONTEXT_LOCK:
            if _SSL_CONTEXT is None:
                import os
                import ssl

                # Mirror httpx: an explicit SSL_CERT_FILE / SSL_CERT_DIR wins
                # (corporate proxy, private CA).  Only when neither is set do we
                # fall back to the certifi bundle.
                cafile = os.environ.get("SSL_CERT_FILE") or None
                capath = os.environ.get("SSL_CERT_DIR") or None
                if cafile is None and capath is None:
                    try:
                        import certifi

                        cafile = certifi.where()
                    except Exception:
                        cafile = None
                try:
                    _SSL_CONTEXT = ssl.create_default_context(cafile=cafile, capath=capath)
                except Exception:
                    _SSL_CONTEXT = ssl.create_default_context()
    return _SSL_CONTEXT


def _embedding_ssl_verify(url: str) -> Any:
    """The ``verify=`` argument for an embedding request to *url*.

    httpx builds an SSL context (loading every CA) whenever ``verify`` is left
    at its default, which costs ~0.8 s on Windows. Embedding endpoints are
    long-lived, so build that context once. Plain-http endpoints never speak
    TLS, so no context is needed at all.
    """
    if disable_ssl_verify_enabled():
        return False
    if url.lower().startswith("https://"):
        return _shared_ssl_context()
    return False


'''

OLD_CLIENT = """                async with httpx.AsyncClient(
                    timeout=timeout, verify=not disable_ssl_verify_enabled()
                ) as client:"""

NEW_CLIENT = """                async with httpx.AsyncClient(
                    timeout=timeout, verify=_embedding_ssl_verify(url)
                ) as client:"""


def _patch_source(text: str) -> tuple[str, list[str]]:
    notes: list[str] = []
    if "_shared_ssl_context" not in text:
        anchor = 'logger = logging.getLogger(__name__)\n'
        if anchor not in text:
            raise SystemExit("anchor 'logger = logging.getLogger(__name__)' not found")
        text = text.replace(anchor, anchor + "\n" + HELPER, 1)
        if "\nimport threading\n" not in text:
            text = text.replace("import json\n", "import json\nimport threading\n", 1)
        notes.append("helper inserted")
    if NEW_CLIENT not in text:
        if OLD_CLIENT not in text:
            raise SystemExit("client-construction anchor not found (already patched?)")
        text = text.replace(OLD_CLIENT, NEW_CLIENT, 1)
        notes.append("verify argument switched to cached context")
    return text, notes


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="report status only")
    ap.add_argument("--revert", action="store_true", help="restore the backup")
    args = ap.parse_args()

    if not TARGET.exists():
        print(f"target not found: {TARGET}")
        return 2

    if args.revert:
        if not BACKUP.exists():
            print("no backup to revert from")
            return 2
        shutil.copy2(BACKUP, TARGET)
        print(f"reverted from {BACKUP.name}")
        return 0

    current = TARGET.read_text(encoding="utf-8")
    if args.check:
        patched = NEW_CLIENT in current and "_shared_ssl_context" in current
        print("applied" if patched else "not applied")
        return 0 if patched else 1

    if NEW_CLIENT in current and "_shared_ssl_context" in current:
        print("already applied")
        return 0

    if not BACKUP.exists():
        shutil.copy2(TARGET, BACKUP)
        print(f"backup written: {BACKUP.name}")

    patched, notes = _patch_source(current)
    TARGET.write_text(patched, encoding="utf-8")
    print("patched:", "; ".join(notes) if notes else "no changes")
    return 0


if __name__ == "__main__":
    sys.exit(main())