"""Versioned advisory model contracts; these entries never load a model.

Repository revisions/licenses were read from the publishers' Hugging Face API.
They pin candidate contracts, not the user's installed artifacts. Resource
figures are conservative initial heuristics, not benchmark measurements.
"""

from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from typing import Any

from deeptutor.services.hardware.probe import GIB

REGISTRY_VERSION = "2026-11-27.2"
QUERY_INSTRUCTION = "Given a question about a textbook, retrieve relevant passages that explain or answer the question."
TIERS = (
    {"id": "H0", "min_ram_gib": 8, "min_dedicated_gpu_gib": 0},
    {"id": "H1", "min_ram_gib": 16, "min_dedicated_gpu_gib": 0},
    {"id": "H2", "min_ram_gib": 16, "min_dedicated_gpu_gib": 6},
    {"id": "H3", "min_ram_gib": 32, "min_dedicated_gpu_gib": 16},
    {"id": "H4", "min_ram_gib": 64, "min_dedicated_gpu_gib": 24},
)


def _embedding(
    model: str,
    revision: str,
    *,
    dim: int,
    max_tokens: int,
    model_max_tokens: int,
    pooling: str,
    query_prefix: str,
    document_prefix: str = "",
    license_id: str = "mit",
    parameters: int | None = None,
    quality_validation: str = "not_tested",
    benchmark_metrics: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "model": model,
        "revision": revision,
        "license": license_id,
        "source": f"https://huggingface.co/{model}/tree/{revision}",
        "revision_source": f"https://huggingface.co/api/models/{model}",
        "tokenizer": {"model": model, "revision": revision},
        "dimensions": dim,
        "max_input_tokens": max_tokens,
        "model_max_input_tokens": model_max_tokens,
        "pooling": pooling,
        "normalize": True,
        "document_prefix": document_prefix,
        "query_prefix": query_prefix,
        "download_bytes": None,
        "weight_bytes_estimate_fp16": parameters * 2 if parameters else None,
        "download_size_status": "not_measured",
        "local_validation": "not_tested",
        "quality_validation": quality_validation,
        "benchmark_metrics": benchmark_metrics,
    }


MODELS = {
    "bge-small-zh": _embedding(
        "BAAI/bge-small-zh-v1.5",
        "7999e1d3359715c523056ef9478215996d62a620",
        dim=512,
        max_tokens=512,
        model_max_tokens=512,
        pooling="cls",
        query_prefix="为这个句子生成表示以用于检索相关文章：",
        parameters=23954432,
        quality_validation="benchmarked_dev_forge_v2",
        benchmark_metrics={
            "corpus": "dev_forge_a_1800q",
            "hybrid_recall_at_5": 0.9083,
            "hybrid_mrr_at_10": 0.6748,
            "zh_recall_at_5": 0.6555,
            "en_dense_recall_at_5": 0.2703,
            "delta_i8s_pp": 0.105,
            "chunks_per_sec_t4": 730.4,
            "peak_vram_mb_t4": 887.4,
            "cosine_top1_mean": 0.65641,
            "cosine_top1_std": 0.04391,
        },
    ),
    "e5-small": _embedding(
        "intfloat/multilingual-e5-small",
        "614241f622f53c4eeff9890bdc4f31cfecc418b3",
        dim=384,
        max_tokens=512,
        model_max_tokens=512,
        pooling="mean",
        query_prefix="query: ",
        document_prefix="passage: ",
        parameters=117654272,
        quality_validation="benchmarked_dev_forge_v2",
        benchmark_metrics={
            "corpus": "dev_forge_a_1800q",
            "hybrid_recall_at_5": 0.8667,
            "hybrid_mrr_at_10": 0.8429,
            "en_mrr_at_10": 0.9672,
            "ood_mrr_at_10": 0.9191,
            "delta_i8s_pp": -0.105,
            "chunks_per_sec_t4": 467.7,
            "peak_vram_mb_t4": 877.2,
            "cosine_top1_mean": 0.86316,
            "cosine_top1_std": 0.01862,
        },
    ),
    "qwen-0.6b": _embedding(
        "Qwen/Qwen3-Embedding-0.6B",
        "97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3",
        dim=1024,
        max_tokens=1024,
        model_max_tokens=32768,
        pooling="last_token",
        query_prefix=f"Instruct: {QUERY_INSTRUCTION}\nQuery:",
        license_id="apache-2.0",
        parameters=595776512,
        quality_validation="benchmarked_dev_forge_v2",
        benchmark_metrics={
            "corpus": "dev_forge_a_1800q",
            "hybrid_recall_at_5": 0.9938,
            "hybrid_mrr_at_10": 0.9826,
            "cross_lingual_recall_at_5": 0.9813,
            "reranked_bge_base_recall_at_5": 0.9990,
            "reranked_bge_base_mrr_at_10": 0.9825,
            "delta_i8s_pp": 0.0,
            "ivf_nprobe32_recall_at_10": 0.9910,
            "chunks_per_sec_t4": 26.5,
            "peak_vram_mb_t4": 9048.8,
            "cosine_top1_mean": 0.61145,
            "cosine_top1_std": 0.08146,
        },
    ),
    "bge-m3": _embedding(
        "BAAI/bge-m3",
        "5617a9f61b028005a4858fdac845db406aefb181",
        dim=1024,
        max_tokens=512,
        model_max_tokens=8192,
        pooling="cls",
        query_prefix="",
        license_id="mit",
        parameters=567754752,
        quality_validation="benchmarked_dev_forge_v2",
        benchmark_metrics={
            "corpus": "dev_forge_a_1800q",
            "hybrid_recall_at_5": 0.9813,
            "hybrid_mrr_at_10": 0.9561,
            "cross_lingual_recall_at_5": 0.9375,
            "ood_recall_at_5": 1.0,
            "reranked_bge_base_recall_at_5": 0.9948,
            "reranked_bge_base_mrr_at_10": 0.9843,
            "delta_i8s_pp": 0.104,
            "ivf_nprobe32_recall_at_10": 0.9428,
            "chunks_per_sec_t4": 66.5,
            "peak_vram_mb_t4": 1893.4,
            "cosine_top1_mean": 0.59026,
            "cosine_top1_std": 0.04890,
        },
    ),
    "qwen-4b": _embedding(
        "Qwen/Qwen3-Embedding-4B",
        "5cf2132abc99cad020ac570b19d031efec650f2b",
        dim=2560,
        max_tokens=1024,
        model_max_tokens=32768,
        pooling="last_token",
        query_prefix=f"Instruct: {QUERY_INSTRUCTION}\nQuery:",
        license_id="apache-2.0",
        parameters=4021774336,
    ),
    "qwen-8b": _embedding(
        "Qwen/Qwen3-Embedding-8B",
        "1d8ad4ca9b3dd8059ad90a75d4983776a23d44af",
        dim=4096,
        max_tokens=1024,
        model_max_tokens=32768,
        pooling="last_token",
        query_prefix=f"Instruct: {QUERY_INSTRUCTION}\nQuery:",
        license_id="apache-2.0",
        parameters=7567295488,
    ),
}

RERANKER_BASE = {
    "model": "BAAI/bge-reranker-base",
    "revision": "2cfc18c9415c912f9d8155881c133215df768a70",
    "license": "mit",
    "source": "https://huggingface.co/BAAI/bge-reranker-base/tree/2cfc18c9415c912f9d8155881c133215df768a70",
    "loader": "AutoModelForSequenceClassification",
    "pair_max_input_tokens": 512,
    "input_content_policy": "body_only_when_local_protocol",
    "windowing": {
        "policy": "bge-sliding-max-v1",
        "default_enabled": False,
        "activation": "explicit_environment:DEEPTUTOR_RERANK_WINDOWING=1",
        "max_pair_tokens": 512,
        "stride": 64,
        "max_windows_per_document": 8,
    },
    "download_bytes": None,
    "local_validation": "not_tested",
    "quality_validation": "benchmarked_dev_forge_v2",
}

# Explicitly unavailable: a model name alone cannot make a causal scorer or a
# multimodal processor work with the current text-only embedding/rerank code.
FUTURE_MODELS = (
    {
        "model": "Qwen/Qwen3-Reranker-0.6B",
        "revision": "e61197ed45024b0ed8a2d74b80b4d909f1255473",
        "license": "apache-2.0",
        "adapter_status": "not_implemented",
        "required_adapter": "causal_yes_no_scoring",
        "enabled": False,
    },
    {
        "model": "Qwen/Qwen3-VL-Embedding-2B",
        "revision": "9f2f7e710d6d81056aa5c0a4f04764fec6bb7bda",
        "license": "apache-2.0",
        "adapter_status": "not_implemented",
        "required_adapter": "image_processor_and_separate_index",
        "enabled": False,
    },
)

_PROFILES = (
    (
        "h0-bge-small-zh",
        "H0",
        "BGE small Chinese / CPU",
        "bge-small-zh",
        None,
        "cpu",
        "float32",
        1,
        0,
        3,
        "requires_contract_validation",
    ),
    (
        "h0-e5-small",
        "H0",
        "E5 small multilingual / CPU",
        "e5-small",
        None,
        "cpu",
        "float32",
        1.5,
        0,
        4,
        "requires_contract_validation",
    ),
    (
        "h1-qwen-cpu",
        "H1",
        "Qwen 0.6B / CPU calibration candidate",
        "qwen-0.6b",
        None,
        "cpu",
        "float32",
        4,
        0,
        5,
        "requires_cpu_calibration",
    ),
    (
        "h2-bge-m3-bge",
        "H2",
        "BGE-M3 + BGE base / CUDA (low-VRAM multilingual Pareto)",
        "bge-m3",
        "bge-base",
        "cuda",
        "float16",
        4,
        2.5,
        6,
        "requires_local_calibration",
    ),
    (
        "h2-qwen-bge",
        "H2",
        "Qwen 0.6B + BGE base / CUDA (high-VRAM quality)",
        "qwen-0.6b",
        "bge-base",
        "cuda",
        "float16",
        5,
        9.5,
        7,
        "requires_local_calibration",
    ),
    (
        "h3-qwen-4b",
        "H3",
        "Qwen 4B + BGE base / CUDA candidate",
        "qwen-4b",
        "bge-base",
        "cuda",
        "float16",
        10,
        11,
        24,
        "explicit_dtype_loader_not_validated",
    ),
    (
        "h4-qwen-8b",
        "H4",
        "Qwen 8B + BGE base / CUDA candidate",
        "qwen-8b",
        "bge-base",
        "cuda",
        "float16",
        20,
        19,
        42,
        "explicit_dtype_loader_not_validated",
    ),
)


def profiles() -> list[dict[str, Any]]:
    result = []
    for pid, tier, name, model_key, rerank, backend, dtype, ram, vram, disk, adapter in _PROFILES:
        embedding = deepcopy(MODELS[model_key])
        document_contract = {
            key: embedding[key]
            for key in (
                "model",
                "revision",
                "tokenizer",
                "dimensions",
                "max_input_tokens",
                "pooling",
                "normalize",
                "document_prefix",
            )
        }
        document_contract["dtype"] = dtype
        document_contract["chunking"] = "must_match_existing_index_or_rebuild"
        fingerprint = hashlib.sha256(
            json.dumps(document_contract, sort_keys=True, ensure_ascii=False).encode()
        ).hexdigest()
        result.append(
            {
                "profile_id": pid,
                "tier": tier,
                "name": name,
                "backend": backend,
                "dtype": dtype,
                "embedding": embedding,
                "reranker": deepcopy(RERANKER_BASE) if rerank else None,
                "visual": None,
                "batch_size": None,
                "batch_status": "requires_local_calibration",
                "download_bytes": None,
                "download_size_status": "not_measured",
                "resource_estimates": {
                    "status": "initial_heuristic_not_measured",
                    "additional_ram_bytes": int(ram * GIB),
                    "additional_vram_bytes": int(vram * GIB),
                    "disk_working_bytes": int(disk * GIB),
                    "excludes": [
                        "user_document_size",
                        "old_and_new_index_coexistence",
                        "concurrent_ocr",
                    ],
                },
                "adapter_status": adapter,
                "query_policy": {
                    "id": "qwen3-textbook-query-v1"
                    if model_key.startswith("qwen")
                    else f"{model_key}-query-v1",
                    "change_requires": ["query_cache_invalidation", "retrieval_evaluation"],
                },
                "document_contract": document_contract,
                "index_fingerprint": fingerprint,
                "index_fingerprint_status": "proposed_contract_not_existing_index_identity",
                "verified": False,
                "evidence": {
                    "local_validation": "not_tested",
                    "quality_validation": embedding.get("quality_validation", "not_tested"),
                    "benchmark_metrics": embedding.get("benchmark_metrics"),
                    "project_baseline": "same_model_names_previously_exercised_on_one_machine"
                    if tier == "H2"
                    else None,
                    "baseline_does_not_verify_this_revision_or_device": True,
                },
                "apply_supported": False,
            }
        )
    return result


def model_registry() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "registry_version": REGISTRY_VERSION,
        "capacity_unit": "GiB",
        "tiers": deepcopy(TIERS),
        "profiles": profiles(),
        "unavailable_models": deepcopy(FUTURE_MODELS),
        "automatic_download": False,
        "automatic_configuration_change": False,
    }
