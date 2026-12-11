"""Stream a user-requested download from their local Ollama instance and check its loaded context."""

import json
import re
from typing import AsyncIterator

import httpx

from deeptutor.services.local_runtime_probe import (
    DEFAULT_OLLAMA_URL,
    MODEL_FOOTPRINTS,
    classify_local_model_slots,
    model_disk_available,
    required_model_disk_bytes,
    validate_loopback_runtime_url,
)

_MODEL = re.compile(r"[a-z0-9._-]+(?::[a-z0-9._-]+)?")


def pull_target(model: str, url: str) -> tuple[str, str]:
    if not _MODEL.fullmatch(model) or len(model) > 128:
        raise ValueError("Invalid Ollama model name.")
    origin = validate_loopback_runtime_url(url, DEFAULT_OLLAMA_URL).removesuffix("/v1")
    available = model_disk_available()
    if available is None or available < required_model_disk_bytes(MODEL_FOOTPRINTS.get(model, 0)):
        raise ValueError("There is insufficient disk space for this model.")
    return origin, model


async def pull_and_verify(origin: str, model: str) -> AsyncIterator[tuple[str, dict]]:
    timeout = httpx.Timeout(120, connect=5)
    async with httpx.AsyncClient(
        base_url=origin, timeout=timeout, trust_env=False, follow_redirects=False
    ) as client:
        async with client.stream(
            "POST", "/api/pull", json={"model": model, "stream": True}
        ) as response:
            response.raise_for_status()
            completed = False
            async for line in response.aiter_lines():
                if not line.strip():
                    continue
                data = json.loads(line)
                if not isinstance(data, dict) or data.get("error"):
                    raise ValueError("Ollama could not download this model.")
                status = data.get("status")
                if not isinstance(status, str):
                    continue
                completed = status == "success"
                progress = {
                    key: data[key] for key in ("total", "completed") if type(data.get(key)) is int
                }
                yield "progress", {"model": model, "status": status[:160], **progress}
            if not completed:
                raise ValueError("Ollama did not finish the download.")
        yield "verifying", {"model": model}
        show = await client.post("/api/show", json={"model": model})
        show.raise_for_status()
        info = show.json()
        capabilities = info.get("capabilities") or []
        slots = classify_local_model_slots(model, capabilities=capabilities)
        if "chat" not in slots:
            yield "downloaded", {"model": model, "slots": slots, "verified_16k": False}
            return
        chat = await client.post(
            "/api/chat",
            json={
                "model": model,
                "stream": False,
                "messages": [{"role": "user", "content": "Reply OK."}],
                "options": {"num_ctx": 16384, "num_predict": 4, "temperature": 0},
            },
        )
        chat.raise_for_status()
        answer = chat.json()
        message = answer.get("message")
        if (
            not answer.get("done")
            or not isinstance(message, dict)
            or not (message.get("content") or message.get("thinking"))
            or answer.get("error")
        ):
            raise ValueError("Ollama did not complete the local chat check.")
        ps = await client.get("/api/ps")
        ps.raise_for_status()
        aliases = {model, model + ":latest"} if ":" not in model else {model}
        running = next(
            (
                r
                for r in ps.json().get("models", [])
                if (r.get("name") or r.get("model")) in aliases
            ),
            {},
        )
        context = running.get("context_length")
        yield (
            "downloaded",
            {
                "model": model,
                "slots": slots,
                "verified_16k": type(context) is int and context >= 16384,
                "effective_num_ctx": context if type(context) is int else None,
            },
        )
