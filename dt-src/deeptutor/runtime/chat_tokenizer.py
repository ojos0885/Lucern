"""Select the chat budget tokenizer only when the first count is requested."""

from __future__ import annotations

import os
from threading import Lock

_table_lock = Lock()


def chat_encoding(text: str = ""):
    """Use the existing offline cl100k table for desktop chat accounting."""
    import tiktoken

    # The server launcher also creates an instance ID, without the desktop flags.
    if not (
        os.environ.get("DEEPTUTOR_DESKTOP_INSTANCE")
        and (
            os.environ.get("DEEPTUTOR_DESKTOP_LAZY_ROUTERS") == "1"
            or os.environ.get("DEEPTUTOR_DESKTOP_WARM_AFTER_HOME") == "1"
            or os.environ.get("DEEPTUTOR_SUPERVISOR_PID")
        )
    ):
        return tiktoken.get_encoding("cl100k_base")

    from tiktoken.registry import ENCODINGS

    # A provider may have loaded the full encoder since an earlier cache miss.
    if (encoding := ENCODINGS.get("cl100k_base")) is not None:
        return encoding

    from deeptutor.services.cognition.memory_prompt import _encoding

    # lru_cache permits duplicate work on concurrent misses. Serialize table
    # construction only, never the actual counts.
    with _table_lock:
        encoding = _encoding()
    if encoding is None:
        raise LookupError("No verified local cl100k table")
    # The shared offline encoder handles ordinary text only. Preserve the
    # SDK's rejection of special tokens so callers use their existing estimates.
    if "<|" in text and any(
        marker in text
        for marker in (
            "<|endoftext|>",
            "<|endofprompt|>",
            "<|fim_prefix|>",
            "<|fim_middle|>",
            "<|fim_suffix|>",
        )
    ):
        raise ValueError("Special token in ordinary text")
    return encoding
