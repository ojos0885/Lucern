"""Voice adapter registry.

Adapters are stateless singletons keyed by the ``adapter`` field on the
resolved config. The OpenAI-compatible pair covers OpenAI, Groq, SiliconFlow,
OpenRouter, Azure OpenAI and local vLLM/LM Studio; add bespoke providers
(DashScope native, ElevenLabs, Gemini, Deepgram) by registering new keys here.
"""

from __future__ import annotations

from collections.abc import Mapping
from importlib import import_module

from deeptutor.services.voice.base import BaseSTTAdapter, BaseTTSAdapter, VoiceProviderError


class _Adapters(Mapping):
    """Construct only the selected backend. Listing keys does not import providers."""

    def __init__(self, entries):
        self.entries = entries
        self.instances = {}

    def __iter__(self):
        return iter(self.entries)

    def __len__(self):
        return len(self.entries)

    def __contains__(self, name):
        return name in self.entries

    def __getitem__(self, name):
        module, cls = self.entries[name]
        if name not in self.instances:
            factory = getattr(import_module(f".{module}", __name__), cls)
            self.instances.setdefault(name, factory())
        return self.instances[name]


TTS_ADAPTERS = _Adapters({
    "local_onnx": ("local_onnx", "LocalOnnxTTSAdapter"),
    "local_qwen3_tts": ("local_qwen3_tts", "LocalQwen3TTSAdapter"),
    "os_native": ("os_native", "OsNativeTTSAdapter"),
    "mimo_tts": ("mimo", "MiMoTTSAdapter"),
    "minimax": ("minimax", "MiniMaxTTSAdapter"),
    "volcengine": ("volcengine", "VolcengineTTSAdapter"),
    "openai_compat": ("openai_compat", "OpenAICompatTTSAdapter"),
    "openrouter_tts": ("openai_compat", "OpenRouterTTSAdapter"),
    "dashscope": ("dashscope", "DashScopeTTSAdapter"),
    "gemini": ("gemini", "GeminiTTSAdapter"),
    "mistral_tts": ("mistral", "MistralTTSAdapter"),
    "xai_tts": ("xai", "XaiTTSAdapter"),
})
STT_ADAPTERS = _Adapters({
    "volcengine": ("volcengine", "VolcengineSTTAdapter"),
    "openai_compat": ("openai_compat", "OpenAICompatSTTAdapter"),
    "dashscope": ("dashscope", "DashScopeSTTAdapter"),
    "mistral_stt": ("mistral", "MistralSTTAdapter"),
    "xai_stt": ("xai", "XaiSTTAdapter"),
})


def __getattr__(name: str):
    for registry in (TTS_ADAPTERS, STT_ADAPTERS):
        for module, cls in registry.entries.values():
            if name == cls:
                return getattr(import_module(f".{module}", __name__), cls)
    raise AttributeError(name)


def get_tts_adapter(name: str) -> BaseTTSAdapter:
    adapter = TTS_ADAPTERS.get(name or "openai_compat")
    if adapter is None:
        raise VoiceProviderError(f"Unsupported TTS adapter: {name!r}")
    return adapter


def get_stt_adapter(name: str) -> BaseSTTAdapter:
    adapter = STT_ADAPTERS.get(name or "openai_compat")
    if adapter is None:
        raise VoiceProviderError(f"Unsupported STT adapter: {name!r}")
    return adapter


__all__ = [
    "TTS_ADAPTERS",
    "STT_ADAPTERS",
    "get_tts_adapter",
    "get_stt_adapter",
    "DashScopeSTTAdapter",
    "DashScopeTTSAdapter",
]
