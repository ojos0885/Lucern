from copy import deepcopy

import pytest

from deeptutor.services.embedding.retrieval_profiles import (
    MODELS,
    QUERY_INSTRUCTION,
    model_registry,
)
from deeptutor.services.embedding.retrieval_recommendations import capacity_tiers, recommend_models
from deeptutor.services.hardware.probe import GIB


def device(ram=16, gpu=8, *, free_ram=None, free_gpu=None, disk=200):
    return {
        "observed_at": "2026-11-01T00:00:00Z",
        "status": "ok",
        "warnings": [],
        "memory": {
            "installed_bytes": ram * GIB,
            "total_bytes": ram * GIB,
            "available_bytes": (free_ram if free_ram is not None else ram) * GIB,
        },
        "gpus": []
        if not gpu
        else [
            {
                "index": 0,
                "name": "Synthetic discrete GPU",
                "total_bytes": gpu * GIB,
                "available_bytes": (free_gpu if free_gpu is not None else gpu) * GIB,
                "memory_kind": "dedicated",
                "backend": "cuda",
            }
        ],
        "disk": {"available_bytes": disk * GIB},
        "power": {"on_battery": False},
    }


@pytest.mark.parametrize(
    "ram,gpu,tier",
    [
        (4, 0, None),
        (8, 0, "H0"),
        (16, 0, "H1"),
        (16, 4, "H1"),
        (16, 6, "H2"),
        (16, 8, "H2"),
        (16, 24, "H2"),
        (32, 32, "H3"),
        (32, 16, "H3"),
        (64, 24, "H4"),
        (64, 48, "H4"),
    ],
)
def test_capacity_uses_minima_without_upper_exclusions(ram, gpu, tier):
    result = capacity_tiers(device(ram, gpu))
    assert result["highest_tier"] == tier
    if tier:
        assert result["eligible_tiers"][0] == "H0"


def test_shared_unified_and_multiple_gpus_cannot_be_added():
    report = device(64, 8)
    report["gpus"] *= 4
    assert capacity_tiers(report)["highest_tier"] == "H2"
    for kind in ("shared", "unified", "unknown"):
        report["gpus"] = [{"memory_kind": kind, "total_bytes": 128 * GIB, "backend": "cuda"}]
        assert capacity_tiers(report)["highest_tier"] == "H1"


def test_installed_ram_not_os_reserved_memory_sets_capacity():
    report = device(16, 8)
    report["memory"]["total_bytes"] = int(15.68 * GIB)
    assert capacity_tiers(report)["highest_tier"] == "H2"
    report["memory"]["installed_bytes"] = None
    result = capacity_tiers(report)
    assert result["highest_tier"] == "H0"
    assert result["ram_boundary_requires_confirmation"] is True


def test_only_declared_small_gpu_telemetry_tolerance():
    report = device(32, 16)
    report["gpus"][0]["total_bytes"] = 16 * GIB - 8 * 1024**2
    result = capacity_tiers(report)
    assert result["highest_tier"] == "H3"
    assert result["gpu_tolerance_used"] is True
    report["gpus"][0]["total_bytes"] = int(15.5 * GIB)
    assert capacity_tiers(report)["highest_tier"] == "H2"


def test_low_available_ram_defers_larger_candidate_without_changing_capacity():
    result = recommend_models(device(16, 8, free_ram=5))
    assert result["capacity"]["highest_tier"] == "H2"
    assert result["recommended"]["tier"] == "H0"
    assert result["configuration_changed"] is False
    assert "available_ram_insufficient" in result["alternatives"][0]["reasons"]


def test_high_gpu_occupancy_selects_cpu_candidate_but_never_changes_settings():
    result = recommend_models(device(16, 8, free_gpu=1))
    assert result["recommended"]["backend"] == "cpu"
    assert result["current_configuration_policy"] == "keep_existing_until_explicit_validated_change"
    assert "available_vram_insufficient" in result["alternatives"][0]["reasons"]


def test_disk_exhaustion_and_zero_available_ram_return_no_runnable_candidate():
    for report in (device(disk=1), device(free_ram=0)):
        result = recommend_models(report)
        assert result["recommended"] is None
        assert all(p["readiness"] == "insufficient_resources" for p in result["alternatives"])


def test_unknown_resources_are_not_replaced_with_zero_or_marked_ready():
    report = device()
    report["memory"]["available_bytes"] = None
    report["gpus"][0]["available_bytes"] = None
    result = recommend_models(report)
    assert result["hardware"]["memory"]["available_bytes"] is None
    assert result["recommended"]["readiness"] == "resources_unknown"
    assert result["recommended"]["verified"] is False


def test_battery_and_speed_prefer_lightweight_candidate():
    report = device(64, 24)
    report["power"]["on_battery"] = True
    assert recommend_models(report)["recommended"]["tier"] == "H0"
    report["power"]["on_battery"] = False
    assert recommend_models(report, preference="speed")["recommended"]["tier"] == "H0"


def test_cpu_default_is_lightweight_and_quality_is_only_a_calibration_candidate():
    report = device(32, 0)
    assert recommend_models(report)["recommended"]["tier"] == "H0"
    candidate = recommend_models(report, preference="quality")["recommended"]
    assert candidate["tier"] == "H1"
    assert candidate["verified"] is False


def test_api_budget_has_no_effect_on_hardware_selection():
    report = device()
    selected = [
        recommend_models(report, api_cost_tier=tier)["recommended"]
        for tier in ("free", "value", "quality")
    ]
    assert selected[0] == selected[1] == selected[2]
    # 8 GiB GPU selects low-VRAM Pareto BGE-M3 (2.5 GiB) and avoids OOM on Qwen3-0.6B (9.5 GiB measured on T4)
    assert selected[0]["profile_id"] == "h2-bge-m3-bge"
    assert selected[0]["embedding"]["model"] == "BAAI/bge-m3"
    res = recommend_models(report)
    qwen_alt = next(p for p in res["alternatives"] if p["profile_id"] == "h2-qwen-bge")
    assert qwen_alt["readiness"] == "insufficient_resources"
    assert "available_vram_insufficient" in qwen_alt["reasons"]


def test_high_tier_never_pairs_8b_embedding_with_large_reranker_or_visual_model():
    item = recommend_models(device(64, 24))["recommended"]
    assert item["tier"] == "H4"
    assert item["reranker"]["model"] == "BAAI/bge-reranker-base"
    assert item["visual"] is None
    assert item["apply_supported"] is False
    assert "explicit_dtype_loader_requires_validation" in item["reasons"]


def test_unknown_backend_does_not_qualify_cuda_profile():
    report = device(32, 32)
    report["gpus"][0]["backend"] = "rocm"
    assert capacity_tiers(report)["highest_tier"] == "H1"
    assert recommend_models(report)["recommended"]["backend"] == "cpu"


def test_single_card_selection_does_not_sum_available_vram():
    report = device(32, 8, free_gpu=3)
    report["gpus"].append(dict(report["gpus"][0], index=1))
    result = recommend_models(report)
    assert result["recommended"]["backend"] == "cpu"


def test_reports_are_copies_and_registry_contract_is_pinned():
    registry = model_registry()
    for item in registry["profiles"]:
        model = item["embedding"]
        assert len(model["revision"]) == 40
        assert model["tokenizer"]["revision"] == model["revision"]
        assert model["license"] in ("mit", "apache-2.0")
        assert len(item["index_fingerprint"]) == 64
        assert item["verified"] is False
        assert item["download_bytes"] is None
    assert all(not item["enabled"] for item in registry["unavailable_models"])
    registry["profiles"][0]["embedding"]["model"] = "changed"
    assert model_registry()["profiles"][0]["embedding"]["model"] != "changed"


def test_query_contract_is_separate_from_document_fingerprint():
    assert MODELS["qwen-0.6b"]["query_prefix"] == f"Instruct: {QUERY_INSTRUCTION}\nQuery:"
    before = next(p for p in model_registry()["profiles"] if p["profile_id"] == "h2-qwen-bge")
    assert before["query_policy"]["id"] == "qwen3-textbook-query-v1"
    assert "query_prefix" not in before["document_contract"]
    assert before["document_contract"]["document_prefix"] == ""
    assert MODELS["e5-small"]["document_prefix"] == "passage: "
    assert MODELS["bge-small-zh"]["dimensions"] == 512
    assert MODELS["e5-small"]["dimensions"] == 384


def test_invalid_preferences_rejected_and_inputs_not_mutated():
    report = device()
    before = deepcopy(report)
    recommend_models(report)
    assert report == before
    with pytest.raises(ValueError):
        recommend_models(report, api_cost_tier="paid-auto")
    with pytest.raises(ValueError):
        recommend_models(report, preference="largest")


def test_reranker_body_policy_and_opt_in_windowing_are_explicit_not_verified():
    profile = next(p for p in model_registry()["profiles"] if p["tier"] == "H2")
    reranker = profile["reranker"]
    assert reranker["input_content_policy"] == "body_only_when_local_protocol"
    assert reranker["windowing"] == {
        "policy": "bge-sliding-max-v1",
        "default_enabled": False,
        "activation": "explicit_environment:DEEPTUTOR_RERANK_WINDOWING=1",
        "max_pair_tokens": 512,
        "stride": 64,
        "max_windows_per_document": 8,
    }
    assert profile["verified"] is False
    assert reranker["local_validation"] == "not_tested"
