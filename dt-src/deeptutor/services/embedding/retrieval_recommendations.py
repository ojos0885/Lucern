"""Explain capacity and current-resource candidates without applying settings."""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Literal

from deeptutor.services.hardware.probe import GIB

from .retrieval_profiles import REGISTRY_VERSION, TIERS, profiles

ApiCostTier = Literal["unspecified", "free", "value", "quality"]
Preference = Literal["balanced", "speed", "quality"]
GPU_CAPACITY_TOLERANCE = 0.01


def _number(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def _capacity_gpu(gpu: dict[str, Any], minimum: int) -> bool:
    total = _number(gpu.get("total_bytes"))
    if total is None:
        return False
    backend = str(gpu.get("backend") or "").lower()
    kind = str(gpu.get("memory_kind") or "").lower()
    if kind == "dedicated" and backend == "cuda":
        return total >= minimum * (1 - GPU_CAPACITY_TOLERANCE)
    # Apple Silicon unified memory (MPS/Metal): apply conservative 70% usable budget
    if kind == "unified" and backend in {"mps", "metal"}:
        return int(total * 0.70) >= minimum * (1 - GPU_CAPACITY_TOLERANCE)
    return False


def capacity_tiers(hardware: dict[str, Any]) -> dict[str, Any]:
    memory = hardware.get("memory", {})
    installed = _number(memory.get("installed_bytes"))
    total = _number(memory.get("total_bytes"))
    ram = installed if installed is not None else total
    basis = "installed_physical" if installed is not None else "os_reported_total"
    eligible, tolerance_used = [], False
    for tier in TIERS:
        if ram is None or ram < tier["min_ram_gib"] * GIB:
            continue
        minimum = tier["min_dedicated_gpu_gib"] * GIB
        qualified = (
            [gpu for gpu in hardware.get("gpus", []) if _capacity_gpu(gpu, minimum)]
            if minimum
            else []
        )
        if minimum and not qualified:
            continue
        eligible.append(tier["id"])
        if qualified and all(gpu["total_bytes"] < minimum for gpu in qualified):
            tolerance_used = True
    boundary = (
        installed is None
        and total is not None
        and any(threshold * GIB * 0.95 <= total < threshold * GIB for threshold in (8, 16, 32, 64))
    )
    return {
        "highest_tier": eligible[-1] if eligible else None,
        "eligible_tiers": eligible,
        "unit": "GiB",
        "ram_capacity_bytes": ram,
        "capacity_basis": basis if ram is not None else "unknown",
        "gpu_capacity_basis": "single_dedicated_framebuffer_no_multi_gpu_sum",
        "gpu_capacity_tolerance_fraction": GPU_CAPACITY_TOLERANCE,
        "gpu_tolerance_used": tolerance_used,
        "ram_boundary_requires_confirmation": boundary,
        "thresholds": deepcopy(TIERS),
    }


def _assess(profile: dict[str, Any], hardware: dict[str, Any]) -> dict[str, Any]:
    item = deepcopy(profile)
    qval = str((item.get("embedding") or {}).get("quality_validation") or "not_tested")
    reasons: list[str] = ["candidate_not_locally_validated"]
    if qval == "not_tested":
        reasons.append("quality_not_independently_validated")
    else:
        reasons.append(f"quality_{qval}")
    blocked, unknown = [], []
    memory = hardware.get("memory", {})
    ram_total = _number(memory.get("total_bytes"))
    ram_free = _number(memory.get("available_bytes"))
    ram_reserve = max(2 * GIB, int((ram_total or 0) * 0.2))
    estimate = item["resource_estimates"]
    if ram_free is None:
        unknown.append("available_ram_unknown")
    elif ram_free < ram_reserve + estimate["additional_ram_bytes"]:
        blocked.append("available_ram_insufficient")
    disk_free = _number(hardware.get("disk", {}).get("available_bytes"))
    if disk_free is None:
        unknown.append("disk_space_unknown")
    elif disk_free < 5 * GIB + estimate["disk_working_bytes"]:
        blocked.append("disk_space_insufficient")
    selected_gpu = None
    gpu_reserve = None
    if item["backend"] == "cuda":
        tier = next(t for t in TIERS if t["id"] == item["tier"])
        candidates = [
            g
            for g in hardware.get("gpus", [])
            if _capacity_gpu(g, tier["min_dedicated_gpu_gib"] * GIB)
        ]
        # Select ONE compatible card with most available memory. No summation.
        measured = [g for g in candidates if _number(g.get("available_bytes")) is not None]
        if measured:
            selected_gpu = max(measured, key=lambda g: g["available_bytes"])
            gpu_reserve = max(int(1.5 * GIB), int(selected_gpu["total_bytes"] * 0.2))
            if selected_gpu["available_bytes"] < gpu_reserve + estimate["additional_vram_bytes"]:
                blocked.append("available_vram_insufficient")
        else:
            unknown.append("available_vram_unknown")
        reasons.append("cuda_runtime_not_probed")
    if hardware.get("power", {}).get("on_battery") is True:
        reasons.append("on_battery_prefer_lightweight")
    if item["tier"] in ("H3", "H4"):
        reasons.append("explicit_dtype_loader_requires_validation")
    if item["tier"] == "H2":
        reasons.append("existing_model_pair_is_not_device_validation")
    readiness = (
        "insufficient_resources"
        if blocked
        else "resources_unknown"
        if unknown
        else "needs_validation"
    )
    item.update(
        readiness=readiness,
        reasons=reasons + blocked + unknown,
        resource_budget={
            "status": "initial_heuristic_not_load_tested",
            "ram_reserve_bytes": ram_reserve,
            "gpu_reserve_bytes": gpu_reserve,
            "disk_reserve_bytes": 5 * GIB,
            "selected_gpu_index": selected_gpu.get("index") if selected_gpu else None,
            "selected_gpu_name": selected_gpu.get("name") if selected_gpu else None,
            "requires_document_and_index_budget": True,
        },
    )
    return item


def recommend_models(
    hardware: dict[str, Any],
    *,
    api_cost_tier: ApiCostTier = "unspecified",
    preference: Preference = "balanced",
    language: str = "zh",
) -> dict[str, Any]:
    if api_cost_tier not in ("unspecified", "free", "value", "quality"):
        raise ValueError("Unsupported API cost tier")
    if preference not in ("balanced", "speed", "quality"):
        raise ValueError("Unsupported preference")
    capacity = capacity_tiers(hardware)
    warnings = deepcopy(hardware.get("warnings", []))
    if capacity["ram_boundary_requires_confirmation"]:
        warnings.append({"code": "ram_capacity_boundary_unknown"})
    if capacity["gpu_tolerance_used"]:
        warnings.append({"code": "gpu_reported_capacity_tolerance"})
    if not capacity["eligible_tiers"]:
        warnings.append(
            {
                "code": "below_local_minimum"
                if capacity["ram_capacity_bytes"] is not None
                else "ram_capacity_unknown"
            }
        )
    candidates = [
        _assess(p, hardware) for p in profiles() if p["tier"] in capacity["eligible_tiers"]
    ]
    candidates.sort(key=lambda p: int(p["tier"][1:]), reverse=True)
    usable = [p for p in candidates if p["readiness"] != "insufficient_resources"]
    # Missing resources are not assumed free. Prefer a measured viable lighter
    # candidate over a larger candidate whose usable resources are unknown.
    measured = [p for p in usable if p["readiness"] != "resources_unknown"]
    pool = measured or usable
    on_battery = hardware.get("power", {}).get("on_battery") is True
    if (
        preference == "speed"
        or on_battery
        or capacity["highest_tier"] in ("H0", "H1")
        and preference != "quality"
    ):
        # Front 5 Pareto finding: bge-small-zh excels on ZH/cross-lingual (0.656 R@5 vs e5 0.411)
        # while e5-small dominates EN/multilingual MRR@10 (0.967 vs bge-small-zh dense 0.270).
        preferred_h0 = "h0-bge-small-zh" if str(language or "zh").lower().startswith("zh") else "h0-e5-small"
        small = [p for p in pool if p["profile_id"] == preferred_h0] or [
            p for p in pool if p["profile_id"] == "h0-bge-small-zh"
        ]
        recommended = small[0] if small else pool[0] if pool else None
        if recommended is not None:
            recommended["reasons"].append("lightweight_preference")
    else:
        recommended = pool[0] if pool else None
    if candidates and (recommended is None or recommended["tier"] != capacity["highest_tier"]):
        warnings.append({"code": "capacity_and_runtime_recommendation_differ"})
    if any(p["readiness"] == "insufficient_resources" for p in candidates):
        warnings.append({"code": "current_resources_limit_candidates"})
    if on_battery:
        warnings.append({"code": "on_battery_prefer_lightweight"})
    alternatives = [
        p for p in candidates if not recommended or p["profile_id"] != recommended["profile_id"]
    ][:2]
    return {
        "schema_version": 1,
        "registry_version": REGISTRY_VERSION,
        "observed_at": hardware.get("observed_at"),
        "status": "partial" if hardware.get("status") == "partial" or not recommended else "ok",
        "warnings": warnings,
        "hardware": deepcopy(hardware),
        "capacity": capacity,
        "recommended": recommended,
        "alternatives": alternatives,
        "api_cost_tier": api_cost_tier,
        "preference": preference,
        "api_cost_tier_affects_hardware_selection": False,
        "configuration_changed": False,
        "automatic_download": False,
        "current_configuration_policy": "keep_existing_until_explicit_validated_change",
        "recommendation_scope": "capacity_and_heuristic_resource_candidates_not_quality_ranking",
    }
