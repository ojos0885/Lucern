"""Verify legacy edge-tts provider has been cleanly retired (ADR-AUDIO-2.0 / D-L1-3)."""

from __future__ import annotations

import pytest

from deeptutor.services.config.provider_runtime import TTS_PROVIDERS, resolve_tts_runtime_config
from deeptutor.services.voice.adapters import TTS_ADAPTERS
from deeptutor.services.voice.options import voice_options


def _legacy_edge_catalog() -> dict:
    return {
        "version": 1,
        "connections": [{"id": "speech", "provider": "edge"}],
        "services": {
            "tts": {
                "active_profile_id": "p",
                "active_model_id": "m",
                "profiles": [
                    {
                        "id": "p",
                        "provider_ref": {"connection_id": "speech", "binding": "edge"},
                        "models": [{"id": "m", "model": "edge-tts"}],
                    }
                ],
            }
        },
    }


def test_edge_provider_and_adapter_are_completely_removed() -> None:
    assert "edge" not in TTS_PROVIDERS
    assert "edge" not in TTS_ADAPTERS
    opts = voice_options("edge", "tts")
    assert opts["models"] == []


def test_legacy_persisted_edge_catalog_never_resolves_to_edge() -> None:
    try:
        cfg = resolve_tts_runtime_config(_legacy_edge_catalog())
    except ValueError as exc:
        assert "retired" in str(exc).lower()
    else:
        assert cfg.provider_name in {"local_onnx", "os_native"}
        assert cfg.adapter in {"local_onnx", "os_native"}
