"""DeepTutor package root.

Importing the package installs the loopback proxy bypass (see
``deeptutor.services.net.proxy_defaults``): the local embedding and rerank
servers must never be reached through the machine's system proxy, and the
bypass has to be in the environment before the first HTTP client is built.
"""

from __future__ import annotations

from deeptutor.services.net import proxy_defaults as _proxy_defaults  # noqa: F401

__all__: list[str] = []
