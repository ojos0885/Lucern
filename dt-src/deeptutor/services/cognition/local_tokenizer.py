"""Read the existing cl100k table locally, without importing LLM providers or editing caches."""

from __future__ import annotations

import base64
import hashlib
import os
from pathlib import Path
import tempfile

# tiktoken's public cl100k_base cache key and pinned table digest.
_TABLE = "9b5ad71b2ce5302211f9c61530b329a4922fc6a4"
_SHA256 = "223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7"

# cl100k_base pre-tokenization, tiktoken_ext.openai_public (MIT, © 2022
# OpenAI, Shantanu Jain). The distribution includes the tiktoken license.
_PATTERN = (
    r"'(?i:[sdmt]|ll|ve|re)|[^\r\n\p{L}\p{N}]?+\p{L}++|\p{N}{1,3}+|"
    r" ?[^\s\p{L}\p{N}]++[\r\n]*+|\s++$|\s*[\r\n]|\s+(?!\S)|\s"
)


def _tables(site: Path):
    # LiteLLM ships in the desktop core, LlamaIndex in the developer install.
    yield site / "litellm/litellm_core_utils/tokenizers" / _TABLE
    yield site / "llama_index/core/_static/tiktoken_cache" / _TABLE
    cache = os.environ.get("TIKTOKEN_CACHE_DIR", os.environ.get("DATA_GYM_CACHE_DIR"))
    if cache is None:
        cache = str(Path(tempfile.gettempdir()) / "data-gym-cache")
    if cache:
        yield Path(cache) / _TABLE


def _verified_table(site: Path) -> bytes | None:
    for path in _tables(site):
        try:
            if not path.is_file() or path.stat().st_size > 1_800_000:
                continue
            with path.open("rb") as stream:
                data = stream.read(1_800_001).replace(b"\r\n", b"\n")
        except OSError:
            continue
        if hashlib.sha256(data).hexdigest() == _SHA256:
            return data
    return None


def ordinary_encoding(tiktoken):
    """Count ordinary text only. No special-token handling or global registry writes."""
    data = _verified_table(Path(tiktoken.__file__).parent.parent)
    if data is None:
        return None
    ranks = {
        base64.b64decode(token, validate=True): int(rank)
        for token, rank in (line.split() for line in data.splitlines())
    }
    return tiktoken.Encoding(
        name="cl100k_base_ordinary",
        pat_str=_PATTERN,
        mergeable_ranks=ranks,
        special_tokens={},
    )
