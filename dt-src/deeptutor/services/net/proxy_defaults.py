"""Keep loopback traffic off the system HTTP proxy.

Why this exists: on Windows the proxy lives in the registry, and ``httpx``
(``trust_env=True``) plus the OpenAI SDK both honour it. Two things then go
wrong, and both bit the local retrieval stack:

* the registry's bypass list lives in ``ProxyOverride`` and is separated by
  **semicolons**, while ``httpx`` splits ``NO_PROXY`` on commas — so
  ``localhost;127.*;…`` arrives as one unusable pattern and bypasses nothing;
* a local embedding server on ``127.0.0.1`` is reached *through* the proxy, and
  when that proxy is down the request does not fail fast: the embedding adapter
  retries its ReadTimeout six times while the turn sits frozen with no error
  the learner can act on.

A loopback address is by definition not proxied, so declare the bypass once, at
import time, before any client object is built. Existing configuration is
preserved — values are appended, never replaced.

The IPv6 loopback goes in as bare ``::1``: ``httpx`` brackets it itself when it
builds the mount pattern, so pre-bracketed ``[::1]`` produces
``all://[[::1]]`` and raises ``InvalidURL`` on the next client construction.
"""

from __future__ import annotations

import os

LOOPBACK_HOSTS: tuple[str, ...] = ("127.0.0.1", "localhost", "::1")

_BYPASS_VARS = ("NO_PROXY", "no_proxy")


def install_loopback_proxy_bypass() -> None:
    """Add the loopback hosts to ``NO_PROXY``/``no_proxy`` (idempotent)."""
    for name in _BYPASS_VARS:
        current = os.environ.get(name, "")
        present = {part.strip().lower() for part in current.split(",") if part.strip()}
        missing = [host for host in LOOPBACK_HOSTS if host.lower() not in present]
        if not missing:
            continue
        parts = [current] if current.strip() else []
        parts.extend(missing)
        os.environ[name] = ",".join(parts)


install_loopback_proxy_bypass()
