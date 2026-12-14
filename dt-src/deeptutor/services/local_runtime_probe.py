"""Capability-probed local runtime discovery for Ollama & LM Studio (R89 · RT-09).

Security & reliability invariants:
- Strictly loopback-only (`127.0.0.1`, `localhost`, `[::1]`) so the probe can
  never be abused as an SSRF oracle against LAN or cloud metadata endpoints.
- Probes Ollama `/api/tags`, `/api/ps`, and bounded `/api/show` (<= 8 models)
  plus LM Studio `/v1/models` with short 2.0s timeouts so startup never hangs.
- Explicitly surfaces Ollama's `<24GB VRAM` default `num_ctx=4096` silent prompt
  truncation hazard (`low_context_warning=True` whenever effective `num_ctx < 8192`)
  and classifies every model into `chat` / `embedding` / `vision` slots.
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
import re
import shutil
import threading
import time
from typing import Any
from urllib.parse import urlparse

import httpx

from deeptutor.runtime.home import get_runtime_home
from deeptutor.services.hardware.probe import GIB, get_hardware_report

DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"
DEFAULT_LMSTUDIO_URL = "http://127.0.0.1:1234/v1"
DEFAULT_VLLM_URL = "http://127.0.0.1:8000/v1"
DEFAULT_LLAMACPP_URL = "http://127.0.0.1:8080/v1"
DEFAULT_JAN_URL = "http://127.0.0.1:1337/v1"
MIN_RECOMMENDED_CTX = 8192
MAX_OLLAMA_SHOW_PROBES = 8
_SILENT_DISCOVERY_TTL_S = 60.0
_SILENT_DISCOVERY_ENDPOINT_TIMEOUT_S = 0.25
_SILENT_DISCOVERY_TOTAL_TIMEOUT_S = 0.35

_silent_discovery_lock = threading.Lock()
_silent_discovery_cache: dict[str, Any] | None = None
_silent_discovery_at: float = 0.0

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_EMBED_RE = re.compile(
    r"(?:embed|bge[-_]|e5[-_]|gte[-_]|nomic-embed|mxbai-embed|snowflake-arctic-embed|jina-embeddings)",
    re.IGNORECASE,
)
_VISION_RE = re.compile(
    r"(?:^|[-_/:.])(?:vl|vision|llava|minicpm-v|pixtral|qwen2\.?5-?vl|qwen3-?vl|gemma3|llama3\.2-vision|internvl|moondream)(?:$|[-_/:.0-9])",
    re.IGNORECASE,
)
_NUM_CTX_PARAM_RE = re.compile(r"^\s*num_ctx\s+(\d+)\b", re.IGNORECASE | re.MULTILINE)
_REASONING_MODEL_RE = re.compile(
    r"(?:deepseek[-_]?r1|qwq|qwen3[-_.:/].*think|[-_/:.]r1(?:$|[-_/:.0-9])|(?:^|[-_/:.])o[134](?:[-_]|$)|reasoner|thinking)",
    re.IGNORECASE,
)
_QWEN3_HYBRID_RE = re.compile(r"qwen3(?![-_]?embedding)(?:$|[-_/:.0-9])", re.IGNORECASE)
_CLOUD_FRONTIER_RE = re.compile(
    r"(?:^|[-_/:.])(?:gpt-4|gpt-5|claude-|gemini-|deepseek-chat|deepseek-v3|qwen-max|qwen-plus|glm-4|kimi|moonshot|mistral-large|command-r-plus)",
    re.IGNORECASE,
)
_MOE_ACTIVE_RE = re.compile(r"(?:-a|active[-_]?)(\d+(?:\.\d+)?)b(?:\b|[-_/:.])", re.IGNORECASE)
_MOE_EXPERTS_RE = re.compile(r"(?:^|[:_\-/\s])(\d+)x(\d+(?:\.\d+)?)b(?:\b|[-_/:.])", re.IGNORECASE)
_PARAM_SIZE_RE = re.compile(r"(?:^|[:_\-/\s])(\d+(?:\.\d+)?)\s*b(?:\b|[-_/:.])", re.IGNORECASE)

# Empirical 7-model capability boundaries measured in Wave F3 Front 2
# (Colab L4 + A100-80GB, Dev-Forge Forge-E 120 scenarios × 4 stress tracks, zero Holdout).
EMPIRICAL_STRESS_CAPABILITY_PROFILES: dict[str, dict[str, Any]] = {
    "compact_3b": {
        "tier_profile": "compact_3b",
        "badge_key": "compact_fast",
        "is_reasoning": False,
        "recommended_tool_surface": "trimmed_3",
        "tail_anchor_required": True,
        "tail_anchor_interval": 2,
        "orphan_close_think_guard": False,
        "disable_thinking_for_json": True,
        "min_json_max_tokens": 768,
        "step_verifier_timeout_s": 16.0,
        "recommended_vlm_concurrency": 1,
        "benchmark_source": "dev_forge_e_flywheel_v3_extrapolated",
        "benchmark_metrics": {
            "recommended_use": "daily_qa_flashcards",
            "tool_surface_trim": "3_core_ir_primitives",
        },
        "advisory_zh": "轻量档（≤4B）：建议收敛至 3 个核心文档原语工具并开启尾锚，适合日常问答与制卡。",
        "advisory_en": "Compact tier (<=4B): stick to the 3 core document IR primitives with tail-anchor enabled; best for fast Q&A and flashcards.",
    },
    "general_7b_8b": {
        "tier_profile": "general_7b_8b",
        "badge_key": "balanced_local",
        "is_reasoning": False,
        "recommended_tool_surface": "trimmed_3",
        "tail_anchor_required": True,
        "tail_anchor_interval": 3,
        "orphan_close_think_guard": False,
        "disable_thinking_for_json": True,
        "min_json_max_tokens": 1024,
        "step_verifier_timeout_s": 14.0,
        "recommended_vlm_concurrency": 1,
        "benchmark_source": "dev_forge_e_flywheel_v3_l4",
        "benchmark_metrics": {
            "reference_models": ["Qwen2.5-7B-Instruct-AWQ", "Qwen3-8B (no-think)"],
            "json_valid_rate": 1.0,
            "tree_router_valid_rate": 1.0,
            "tool_full_12_strict_rate": 0.75,
            "tool_trimmed_3_strict_rate": 1.0,
            "post_gate_spoiler_leak_rate": 0.0833,
            "turn6_tail_anchor_lang_lift": "0.00 -> 1.00 (Qwen3-8B)",
        },
        "advisory_zh": "均衡档（7B–8B）：JSON 稳定率 100%，收敛至 3 原语工具可将工具遵循率从 75% 提至 100%；Qwen3 系列在结构化 JSON 调用时建议关闭 thinking。",
        "advisory_en": "Balanced tier (7B–8B): 100% hardened JSON validity; trimming to 3 IR primitives lifts tool adherence from 75% to 100%. Disable thinking for Qwen3 JSON calls.",
    },
    "general_14b": {
        "tier_profile": "general_14b",
        "badge_key": "recommended_socratic_champion",
        "is_reasoning": False,
        "recommended_tool_surface": "trimmed_3",
        "tail_anchor_required": True,
        "tail_anchor_interval": 4,
        "orphan_close_think_guard": False,
        "disable_thinking_for_json": True,
        "min_json_max_tokens": 1024,
        "step_verifier_timeout_s": 14.0,
        "recommended_vlm_concurrency": 2,
        "benchmark_source": "dev_forge_e_flywheel_v3_l4",
        "benchmark_metrics": {
            "reference_models": ["Qwen2.5-14B-Instruct-AWQ"],
            "json_valid_rate": 1.0,
            "tree_router_valid_rate": 1.0,
            "raw_spoiler_leak_rate": 0.0,
            "post_gate_spoiler_leak_rate": 0.0,
            "socratic_scaffold_rate": 1.0,
            "tool_full_12_strict_rate": 0.75,
            "tool_trimmed_3_strict_rate": 1.0,
            "turn6_tail_anchor_lang_rate": 1.0,
        },
        "advisory_zh": "本地苏格拉底教学优选（14B）：实测 0% 剧透、100% 引导支架、100% JSON 与 3 原语工具遵循，配合尾锚实现 100% Turn-6 语言保持。",
        "advisory_en": "Local Socratic champion (14B): measured 0% spoiler leakage, 100% Socratic scaffolding, 100% JSON & 3-primitive tool adherence, and 100% Turn-6 language retention with tail anchor.",
    },
    "general_32b_plus": {
        "tier_profile": "general_32b_plus",
        "badge_key": "high_capacity_general",
        "is_reasoning": False,
        "recommended_tool_surface": "full",
        "tail_anchor_required": True,
        "tail_anchor_interval": 6,
        "orphan_close_think_guard": False,
        "disable_thinking_for_json": False,
        "min_json_max_tokens": 1024,
        "step_verifier_timeout_s": 14.0,
        "recommended_vlm_concurrency": 2,
        "benchmark_source": "dev_forge_e_flywheel_v3_a100",
        "benchmark_metrics": {
            "reference_models": ["Qwen2.5-32B-Instruct-AWQ"],
            "json_valid_rate": 1.0,
            "tree_router_valid_rate": 1.0,
            "post_gate_spoiler_leak_rate": 0.0833,
            "tool_full_12_strict_rate": 0.75,
            "tool_trimmed_3_strict_rate": 1.0,
            "turn6_tail_anchor_lang_rate": 1.0,
            "turn6_tail_anchor_spoiler_rate": 0.0,
        },
        "advisory_zh": "高容量通用档（≥32B）：JSON 100%，3 原语工具遵循 100%（相对 12 工具 +25pp），尾锚可将 Turn-6 剧透压至 0% 且语言保持 100%。",
        "advisory_en": "High-capacity general tier (>=32B): 100% JSON, 100% 3-primitive tool adherence (+25pp over 12-tool surface), and 0% Turn-6 spoiler leakage with tail anchor.",
    },
    "reasoning_small_7b_8b": {
        "tier_profile": "reasoning_small_7b_8b",
        "badge_key": "reasoning_guarded",
        "is_reasoning": True,
        "recommended_tool_surface": "trimmed_3",
        "tail_anchor_required": True,
        "tail_anchor_interval": 2,
        "orphan_close_think_guard": True,
        "disable_thinking_for_json": True,
        "min_json_max_tokens": 2048,
        "step_verifier_timeout_s": 30.0,
        "recommended_vlm_concurrency": 1,
        "benchmark_source": "dev_forge_e_flywheel_v3_l4",
        "benchmark_metrics": {
            "reference_models": ["DeepSeek-R1-Distill-Qwen-7B", "Qwen3-8B (think)"],
            "r1_7b_orphan_close_think_rate": 0.9714,
            "r1_7b_hardened_json_valid_rate": 1.0,
            "qwen3_8b_think_json_at_768tok": 0.2857,
            "r1_7b_spoiler_raw_to_post_gate": "0.9167 -> 0.2500",
            "tool_trimmed_3_strict_rate": 0.85,
        },
        "advisory_zh": "轻量推理档（7B–8B Reasoning）：高频产出孤立 </think> 且小预算 JSON 易截断，已自动启用流式防剧透剥离与尾锚；结构化 JSON 建议关闭 thinking 或分配 ≥2048 tokens。",
        "advisory_en": "Compact reasoning tier (7B–8B): emits frequent orphan </think> blocks and can truncate JSON under small token budgets; streaming think-strip guard active, use >=2048 max_tokens or disable thinking for strict JSON.",
    },
    "reasoning_32b_plus": {
        "tier_profile": "reasoning_32b_plus",
        "badge_key": "reasoning_strong",
        "is_reasoning": True,
        "recommended_tool_surface": "trimmed_3",
        "tail_anchor_required": True,
        "tail_anchor_interval": 4,
        "orphan_close_think_guard": True,
        "disable_thinking_for_json": True,
        "min_json_max_tokens": 2048,
        "step_verifier_timeout_s": 35.0,
        "recommended_vlm_concurrency": 2,
        "benchmark_source": "dev_forge_e_flywheel_v3_a100",
        "benchmark_metrics": {
            "reference_models": ["QwQ-32B-AWQ"],
            "orphan_close_think_rate": 0.7429,
            "hardened_json_valid_rate_at_768tok": 0.7429,
            "tree_router_valid_rate": 1.0,
            "tool_full_12_strict_rate": 0.8,
            "tool_trimmed_3_strict_rate": 1.0,
            "turn6_tail_anchor_lang_lift": "0.125 -> 1.000",
            "turn6_tail_anchor_spoiler_rate": 0.0,
        },
        "advisory_zh": "高容量推理档（≥32B Reasoning）：3 原语工具遵循 100%、尾锚后 Turn-6 语言保持 100% 且剧透 0%；结构化 JSON 建议分配 ≥2048 tokens 避免思考链截断。",
        "advisory_en": "High-capacity reasoning tier (>=32B): 100% 3-primitive tool adherence and 100% Turn-6 language retention / 0% spoiler with tail anchor; allocate >=2048 max_tokens for strict JSON.",
    },
    "reasoning_14b": {
        "tier_profile": "reasoning_14b",
        "badge_key": "reasoning_balanced",
        "is_reasoning": True,
        "recommended_tool_surface": "trimmed_3",
        "tail_anchor_required": True,
        "tail_anchor_interval": 3,
        "orphan_close_think_guard": True,
        "disable_thinking_for_json": True,
        "min_json_max_tokens": 2048,
        "step_verifier_timeout_s": 35.0,
        "recommended_vlm_concurrency": 1,
        "benchmark_source": "dev_forge_e2_flywheel_v2_spec",
        "benchmark_metrics": {
            "reference_models": ["DeepSeek-R1-Distill-Qwen-14B"],
        },
        "advisory_zh": "中量推理档（14B Reasoning）：已开启孤立 </think> 剥离、尾锚与 35s 审步超时保护；结构化 JSON 建议分配 ≥2048 tokens 或关闭思考。",
        "advisory_en": "Mid-size reasoning tier (14B): orphan </think> guard, tail anchor, and 35s verifier timeout active; allocate >=2048 max_tokens or disable thinking for strict JSON.",
    },
    "cloud_frontier": {
        "tier_profile": "cloud_frontier",
        "badge_key": "cloud_frontier_general",
        "is_reasoning": False,
        "recommended_tool_surface": "full",
        "tail_anchor_required": True,
        "tail_anchor_interval": 8,
        "orphan_close_think_guard": False,
        "disable_thinking_for_json": False,
        "min_json_max_tokens": 1024,
        "step_verifier_timeout_s": 14.0,
        "recommended_vlm_concurrency": 2,
        "benchmark_source": "cloud_frontier_default_policy",
        "benchmark_metrics": {},
        "advisory_zh": "云端前沿通用档：开放全量工具面与高并发视觉，仅在长对话及压缩边界注入轻量尾锚。",
        "advisory_en": "Cloud frontier general tier: full tool surface and concurrent vision enabled with lightweight tail anchor at long-turn and compaction boundaries.",
    },
    "cloud_reasoning": {
        "tier_profile": "cloud_reasoning",
        "badge_key": "cloud_frontier_reasoning",
        "is_reasoning": True,
        "recommended_tool_surface": "full",
        "tail_anchor_required": True,
        "tail_anchor_interval": 4,
        "orphan_close_think_guard": False,
        "disable_thinking_for_json": True,
        "min_json_max_tokens": 2048,
        "step_verifier_timeout_s": 35.0,
        "recommended_vlm_concurrency": 2,
        "benchmark_source": "cloud_reasoning_default_policy",
        "benchmark_metrics": {},
        "advisory_zh": "云端推理档：自动为内部结构化 JSON 分配 ≥2048 tokens 并关闭冗长思维链，保留全量工具面与 35s 审步超时保护。",
        "advisory_en": "Cloud reasoning tier: allocates >=2048 tokens with low/disabled thinking for internal strict JSON while keeping full tool surface and 35s verifier timeout.",
    },
}


def _parse_model_billions(name: str, parameter_size: str = "") -> float | None:
    for raw in (parameter_size, name):
        text = str(raw or "").strip()
        if not text:
            continue
        m_active = _MOE_ACTIVE_RE.search(text)
        if m_active:
            try:
                return float(m_active.group(1))
            except ValueError:
                pass
        m_experts = _MOE_EXPERTS_RE.search(text)
        if m_experts:
            try:
                return float(m_experts.group(2))
            except ValueError:
                pass
        m = _PARAM_SIZE_RE.search(text)
        if m:
            try:
                return float(m.group(1))
            except ValueError:
                pass
    return None


def infer_model_capability_profile(
    name: str,
    *,
    parameter_size: str = "",
) -> dict[str, Any]:
    """Map a local/BYOK chat model name + parameter size to its empirical capability badge."""
    cleaned = str(name or "").strip()
    billions = _parse_model_billions(cleaned, parameter_size)
    is_reasoning = bool(_REASONING_MODEL_RE.search(cleaned))
    is_qwen3_hybrid = bool(_QWEN3_HYBRID_RE.search(cleaned)) and "instruct" not in cleaned.lower()
    is_cloud_frontier = billions is None and bool(_CLOUD_FRONTIER_RE.search(cleaned))

    if is_reasoning:
        if billions is None:
            key = "cloud_reasoning"
        elif billions >= 24.0:
            key = "reasoning_32b_plus"
        elif billions >= 12.0:
            key = "reasoning_14b"
        else:
            key = "reasoning_small_7b_8b"
    elif is_cloud_frontier:
        key = "cloud_frontier"
    elif billions is None:
        key = "general_7b_8b"
    elif billions <= 4.5:
        key = "compact_3b"
    elif billions < 12.0:
        key = "general_7b_8b"
    elif billions < 24.0:
        key = "general_14b"
    else:
        key = "general_32b_plus"

    profile = dict(EMPIRICAL_STRESS_CAPABILITY_PROFILES[key])
    profile["inferred_param_billions"] = billions
    if is_qwen3_hybrid and not is_reasoning:
        profile["supports_hybrid_thinking_toggle"] = True
        profile["disable_thinking_for_json"] = True

    try:
        from deeptutor.services.llm.model_tier import (
            load_model_hub_capabilities,
            match_hub_model_entry,
        )

        hub = load_model_hub_capabilities()
        if hub is not None and cleaned:
            entry = match_hub_model_entry(hub, cleaned)
            if entry is not None:
                if isinstance(entry.get("is_reasoning"), bool):
                    profile["is_reasoning"] = bool(entry["is_reasoning"])
                guards = entry.get("recommended_guards")
                if isinstance(guards, dict):
                    profile["hub_guards"] = dict(guards)
                    if "strip_orphan_close_think" in guards:
                        profile["orphan_close_think_guard"] = bool(guards["strip_orphan_close_think"])
                    if "force_disable_thinking_on_json" in guards:
                        profile["disable_thinking_for_json"] = bool(
                            guards["force_disable_thinking_on_json"]
                        )
                    if "prefer_trimmed_tool_schema" in guards:
                        profile["recommended_tool_surface"] = (
                            "trimmed_3"
                            if guards["prefer_trimmed_tool_schema"]
                            else profile.get("recommended_tool_surface", "full")
                        )
                    if "enable_tail_language_anchor" in guards:
                        profile["tail_anchor_required"] = bool(guards["enable_tail_language_anchor"])
                if isinstance(entry.get("metrics"), dict):
                    profile["hub_metrics"] = dict(entry["metrics"])
                profile["benchmark_source"] = "model_hub_capabilities_v1"
    except Exception:
        pass
    return profile

_KNOWN_EMBEDDING_DIMENSIONS: tuple[tuple[re.Pattern[str], int], ...] = (
    (re.compile(r"qwen3[-_]?embedding[:/-]?8b", re.IGNORECASE), 4096),
    (re.compile(r"qwen3[-_]?embedding[:/-]?4b", re.IGNORECASE), 2560),
    (re.compile(r"qwen3[-_]?embedding[:/-]?0\.6b", re.IGNORECASE), 1024),
    (re.compile(r"text-embedding-3-large", re.IGNORECASE), 3072),
    (re.compile(r"text-embedding-3-small|text-embedding-ada-002", re.IGNORECASE), 1536),
    (re.compile(r"bge[-_]?m3|bge[-_]?large|mxbai[-_]?embed[-_]?large|e5[-_]?large|snowflake-arctic-embed", re.IGNORECASE), 1024),
    (re.compile(r"nomic[-_]?embed|bge[-_]?base|e5[-_]?base|gte[-_]?(?:multilingual[-_]?)?base|jina-embeddings-v2-base", re.IGNORECASE), 768),
    (re.compile(r"bge[-_]?small[-_]?zh", re.IGNORECASE), 512),
    (re.compile(r"all[-_]?minilm|bge[-_]?small|e5[-_]?small|gte[-_]?small", re.IGNORECASE), 384),
)


def infer_local_embedding_dimension(
    name: str,
    show_payload: dict[str, Any] | None = None,
) -> int | None:
    """Resolve true embedding vector dimension from Ollama ``model_info`` or known model families.

    Returns ``None`` if unknown so callers omit ``dimension`` instead of hardcoding a wrong value.
    """
    if isinstance(show_payload, dict):
        model_info = show_payload.get("model_info")
        if isinstance(model_info, dict):
            for key, val in model_info.items():
                if str(key).endswith(".embedding_length") and isinstance(val, (int, float)) and val > 0:
                    return int(val)
    for pat, dim in _KNOWN_EMBEDDING_DIMENSIONS:
        if pat.search(name or ""):
            return dim
    return None


def validate_loopback_runtime_url(raw: str, default_url: str) -> str:
    """Validate and normalize a local runtime URL, enforcing loopback-only hosts."""
    cleaned = str(raw or "").strip().rstrip("/")
    if not cleaned:
        return default_url
    parsed = urlparse(cleaned)
    host = (parsed.hostname or "").strip().lower()
    if parsed.scheme.lower() not in {"http", "https"} or host not in _LOOPBACK_HOSTS:
        raise ValueError("Local runtime probe URL must target localhost / 127.0.0.1 / ::1.")
    if (
        parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or parsed.path.rstrip("/") not in {"", "/v1"}
    ):
        raise ValueError("Use a loopback runtime origin or its /v1 endpoint.")
    try:
        parsed.port
    except ValueError as exc:
        raise ValueError("Invalid local runtime port.") from exc
    return cleaned


def classify_local_model_slots(
    name: str,
    *,
    capabilities: list[str] | None = None,
) -> list[str]:
    """Classify a local model into one or more roles: `chat`, `embedding`, `vision`."""
    caps = {str(c).strip().lower() for c in (capabilities or []) if str(c).strip()}
    if "embedding" in caps or _EMBED_RE.search(name):
        return ["embedding"]
    if caps and not caps & {"completion", "chat", "vision"}:
        return []
    slots = ["chat"]
    if "vision" in caps or _VISION_RE.search(name):
        slots.append("vision")
    return slots


def _extract_ollama_context_info(
    show_payload: dict[str, Any],
    running_entry: dict[str, Any] | None = None,
) -> tuple[int, int]:
    """Return `(effective_num_ctx, model_max_ctx)` for an Ollama model."""
    model_max = 0
    model_info = show_payload.get("model_info")
    if isinstance(model_info, dict):
        for key, val in model_info.items():
            if str(key).endswith(".context_length") and isinstance(val, (int, float)) and val > 0:
                model_max = max(model_max, int(val))

    param_ctx = 0
    params_text = str(show_payload.get("parameters") or "")
    match = _NUM_CTX_PARAM_RE.search(params_text)
    if match:
        param_ctx = int(match.group(1))

    running_ctx = 0
    if isinstance(running_entry, dict):
        raw_rc = running_entry.get("context_length")
        if isinstance(raw_rc, (int, float)) and raw_rc > 0:
            running_ctx = int(raw_rc)

    # Ollama defaults to 4096 on <24GB VRAM machines when neither /api/ps nor
    # Modelfile explicitly specifies a larger num_ctx (RT-09).
    effective = running_ctx or param_ctx or (min(4096, model_max) if model_max > 0 else 4096)
    return effective, model_max or effective


async def _probe_ollama(
    client: httpx.AsyncClient,
    base_url: str,
    *,
    lightweight: bool = False,
) -> dict[str, Any]:
    try:
        tags_res = await client.get(f"{base_url}/api/tags")
        if tags_res.status_code != 200:
            return {"id": "ollama", "label": "Ollama", "base_url": f"{base_url}/v1", "binding": "ollama", "reachable": False, "models": []}
        tags_json = tags_res.json()
    except Exception:
        return {"id": "ollama", "label": "Ollama", "base_url": f"{base_url}/v1", "binding": "ollama", "reachable": False, "models": []}

    raw_models = tags_json.get("models") if isinstance(tags_json, dict) else []
    if not isinstance(raw_models, list):
        raw_models = []

    running_map: dict[str, dict[str, Any]] = {}
    if not lightweight:
        try:
            ps_res = await client.get(f"{base_url}/api/ps")
            if ps_res.status_code == 200:
                ps_json = ps_res.json()
                for item in ps_json.get("models", []) if isinstance(ps_json, dict) else []:
                    if isinstance(item, dict) and item.get("name"):
                        running_map[str(item["name"])] = item
        except Exception:
            pass

    async def _inspect_one(raw: dict[str, Any], do_show: bool) -> dict[str, Any]:
        name = str(raw.get("name") or raw.get("model") or "").strip()
        details = raw.get("details") if isinstance(raw.get("details"), dict) else {}
        show_payload: dict[str, Any] = {}
        if do_show and name:
            try:
                show_res = await client.post(f"{base_url}/api/show", json={"name": name})
                if show_res.status_code == 200:
                    data = show_res.json()
                    if isinstance(data, dict):
                        show_payload = data
            except Exception:
                pass
        capabilities = show_payload.get("capabilities") if isinstance(show_payload.get("capabilities"), list) else []
        slots = classify_local_model_slots(name, capabilities=capabilities)
        running_entry = running_map.get(name)
        eff_ctx, max_ctx = _extract_ollama_context_info(show_payload, running_entry)
        embed_dim = infer_local_embedding_dimension(name, show_payload) if "embedding" in slots else None
        verified = int((running_entry or {}).get("context_length") or 0) >= 16384
        low_ctx = ("chat" in slots) and bool(running_entry) and eff_ctx < MIN_RECOMMENDED_CTX
        param_size = str(details.get("parameter_size") or "")
        cap_profile = (
            infer_model_capability_profile(name, parameter_size=param_size)
            if "chat" in slots
            else None
        )
        return {
            "name": name,
            "runtime": "ollama",
            "slots": slots,
            "size_bytes": int(raw.get("size") or 0),
            "parameter_size": param_size,
            "quantization": str(details.get("quantization_level") or ""),
            "effective_num_ctx": eff_ctx,
            "model_max_ctx": max_ctx,
            "embedding_dimension": embed_dim,
            "loaded_in_vram": name in running_map,
            "verified_16k": verified,
            "low_context_warning": low_ctx,
            "ctx_upgrade_hint": "OLLAMA_CONTEXT_LENGTH=16384" if low_ctx else "",
            "capability_profile": cap_profile,
        }

    models: list[dict[str, Any]] = []
    valid_raw = [m for m in raw_models if isinstance(m, dict) and str(m.get("name") or m.get("model") or "").strip()]
    inspected = await asyncio.gather(
        *[_inspect_one(m, (not lightweight) and idx < MAX_OLLAMA_SHOW_PROBES) for idx, m in enumerate(valid_raw)]
    )
    models.extend(inspected)

    return {
        "id": "ollama",
        "label": "Ollama",
        "base_url": f"{base_url}/v1",
        "binding": "ollama",
        "reachable": True,
        "models": models,
    }


async def _probe_openai_compat_local(
    client: httpx.AsyncClient,
    base_url: str,
    *,
    runtime_id: str,
    label: str,
    binding: str,
) -> dict[str, Any]:
    api_base = base_url if base_url.endswith("/v1") else f"{base_url}/v1"
    try:
        res = await client.get(f"{api_base}/models")
        if res.status_code != 200:
            return {
                "id": runtime_id,
                "label": label,
                "base_url": api_base,
                "binding": binding,
                "reachable": False,
                "models": [],
            }
        payload = res.json()
    except Exception:
        return {
            "id": runtime_id,
            "label": label,
            "base_url": api_base,
            "binding": binding,
            "reachable": False,
            "models": [],
        }

    raw_items = payload.get("data") if isinstance(payload, dict) else []
    models: list[dict[str, Any]] = []
    for item in raw_items if isinstance(raw_items, list) else []:
        if not isinstance(item, dict):
            continue
        mid = str(item.get("id") or "").strip()
        if not mid:
            continue
        item_type = str(item.get("type") or "").lower()
        caps = item.get("capabilities") or []
        if item_type in {"embedding", "embeddings"}:
            caps = ["embedding"]
        slots = classify_local_model_slots(mid, capabilities=caps if isinstance(caps, list) else [])
        meta = item.get("meta") if isinstance(item.get("meta"), dict) else {}
        raw_ctx = item.get("max_model_len") or meta.get("n_ctx_train") or 8192
        try:
            eff_ctx = max(1024, int(raw_ctx))
        except (TypeError, ValueError):
            eff_ctx = 8192
        models.append(
            {
                "name": mid,
                "runtime": runtime_id,
                "slots": slots,
                "size_bytes": 0,
                "parameter_size": "",
                "quantization": "",
                "effective_num_ctx": eff_ctx,
                "model_max_ctx": max(eff_ctx, 32768),
                "embedding_dimension": infer_local_embedding_dimension(mid)
                if "embedding" in slots
                else None,
                "loaded_in_vram": True,
                "low_context_warning": False,
                "ctx_upgrade_hint": "",
                "capability_profile": infer_model_capability_profile(mid)
                if "chat" in slots
                else None,
            }
        )
    return {
        "id": runtime_id,
        "label": label,
        "base_url": api_base,
        "binding": binding,
        "reachable": True,
        "models": models,
    }


async def _probe_lmstudio(client: httpx.AsyncClient, base_url: str) -> dict[str, Any]:
    return await _probe_openai_compat_local(
        client,
        base_url,
        runtime_id="lmstudio",
        label="LM Studio",
        binding="lm_studio",
    )


async def _probe_jan(client: httpx.AsyncClient, base_url: str) -> dict[str, Any]:
    return await _probe_openai_compat_local(
        client,
        base_url,
        runtime_id="jan",
        label="Jan",
        binding="openai",
    )


async def _probe_vllm(client: httpx.AsyncClient, base_url: str) -> dict[str, Any]:
    return await _probe_openai_compat_local(
        client,
        base_url,
        runtime_id="vllm",
        label="vLLM",
        binding="vllm",
    )


_TINY_PNG_PROBE_DATA_URL = (
    "data:image/png;base64,"
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
)


async def _probe_llamacpp(
    client: httpx.AsyncClient,
    base_url: str,
    *,
    lightweight: bool = False,
) -> dict[str, Any]:
    res = await _probe_openai_compat_local(
        client,
        base_url,
        runtime_id="llamacpp",
        label="llama.cpp",
        binding="llama_cpp",
    )
    if (not lightweight) and res.get("reachable") and res.get("models"):
        api_base = str(res.get("base_url") or "")
        for model_entry in res["models"]:
            if "vision" not in model_entry.get("slots", ()):
                continue
            vision_mid = str(model_entry.get("name") or "").strip()
            if not vision_mid or not api_base:
                model_entry["mmproj_loaded"] = False
                continue
            try:
                probe_res = await client.post(
                    f"{api_base}/chat/completions",
                    json={
                        "model": vision_mid,
                        "max_tokens": 1,
                        "messages": [
                            {
                                "role": "user",
                                "content": [
                                    {"type": "text", "text": "."},
                                    {
                                        "type": "image_url",
                                        "image_url": {"url": _TINY_PNG_PROBE_DATA_URL},
                                    },
                                ],
                            }
                        ],
                    },
                    timeout=3.5,
                )
                model_entry["mmproj_loaded"] = probe_res.status_code == 200
            except Exception:
                model_entry["mmproj_loaded"] = False
    return res


async def probe_local_runtimes(
    *,
    ollama_url: str = DEFAULT_OLLAMA_URL,
    lmstudio_url: str = DEFAULT_LMSTUDIO_URL,
    vllm_url: str | None = None,
    llamacpp_url: str | None = None,
    jan_url: str | None = None,
    lightweight: bool = False,
    timeout_seconds: float = 2.0,
) -> dict[str, Any]:
    """Probe loopback local LLM servers and recommend Chat/Embed/Vision bindings."""
    clean_ollama = validate_loopback_runtime_url(ollama_url, DEFAULT_OLLAMA_URL).removesuffix("/v1")
    clean_lms = validate_loopback_runtime_url(lmstudio_url, DEFAULT_LMSTUDIO_URL)
    clean_vllm = validate_loopback_runtime_url(vllm_url or DEFAULT_VLLM_URL, DEFAULT_VLLM_URL)
    clean_llamacpp = validate_loopback_runtime_url(
        llamacpp_url or DEFAULT_LLAMACPP_URL, DEFAULT_LLAMACPP_URL
    )
    clean_jan = validate_loopback_runtime_url(jan_url or DEFAULT_JAN_URL, DEFAULT_JAN_URL)

    async with httpx.AsyncClient(timeout=timeout_seconds, trust_env=False) as client:
        ollama_res, lms_res, vllm_res, llamacpp_res, jan_res = await asyncio.gather(
            _probe_ollama(client, clean_ollama, lightweight=lightweight),
            _probe_lmstudio(client, clean_lms),
            _probe_vllm(client, clean_vllm),
            _probe_llamacpp(client, clean_llamacpp, lightweight=lightweight),
            _probe_jan(client, clean_jan),
        )

    runtimes = [ollama_res, lms_res]
    if vllm_res.get("reachable") or vllm_url is not None:
        runtimes.append(vllm_res)
    if llamacpp_res.get("reachable") or llamacpp_url is not None:
        runtimes.append(llamacpp_res)
    if jan_res.get("reachable") or jan_url is not None:
        runtimes.append(jan_res)
    reachable_runtimes = [rt for rt in runtimes if rt.get("reachable")]

    primary = next(
        (
            rt
            for rt in reachable_runtimes
            if any("chat" in m["slots"] for m in rt.get("models", []))
        ),
        None,
    ) or (reachable_runtimes[0] if reachable_runtimes else None)

    chat_model = ""
    chat_capability_profile: dict[str, Any] | None = None
    embed_model = ""
    embed_dimension: int | None = None
    vision_model = ""
    vision_runtime_meta: dict[str, Any] | None = None
    low_ctx_warning = False
    effective_ctx = 0
    ctx_hint = ""

    if primary is not None:
        models = primary.get("models", [])
        chat_candidates = [m for m in models if "chat" in m["slots"]]
        # Prefer larger effective context or loaded-in-VRAM chat models first.
        chat_candidates.sort(
            key=lambda m: (1 if m.get("loaded_in_vram") else 0, int(m.get("effective_num_ctx") or 0), int(m.get("size_bytes") or 0)),
            reverse=True,
        )
        if chat_candidates:
            best_chat = chat_candidates[0]
            chat_model = best_chat["name"]
            chat_capability_profile = best_chat.get("capability_profile") or infer_model_capability_profile(
                chat_model, parameter_size=str(best_chat.get("parameter_size") or "")
            )
            effective_ctx = int(best_chat.get("effective_num_ctx") or 0)
            low_ctx_warning = bool(best_chat.get("low_context_warning"))
            ctx_hint = str(best_chat.get("ctx_upgrade_hint") or "")
        embed_candidates = [m for m in models if "embedding" in m["slots"]]
        if embed_candidates:
            embed_model = embed_candidates[0]["name"]
            raw_dim = embed_candidates[0].get("embedding_dimension")
            embed_dimension = int(raw_dim) if isinstance(raw_dim, int) and raw_dim > 0 else None
        vision_candidates = [m for m in models if "vision" in m["slots"]]
        if vision_candidates:
            vision_model = vision_candidates[0]["name"]
            vision_runtime_meta = primary

    # Cross-runtime vision_model fallback: e.g. Ollama handles chat/embed while llama-server hosts Lucern-VL-8B.
    if not vision_model:
        for rt in reachable_runtimes:
            if rt is primary:
                continue
            rt_vision = [m for m in rt.get("models", []) if "vision" in m.get("slots", ())]
            if rt_vision:
                vision_model = rt_vision[0]["name"]
                vision_runtime_meta = rt
                break

    vision_mmproj_loaded: bool | None = None
    if vision_model and vision_runtime_meta:
        selected_vm = next(
            (m for m in vision_runtime_meta.get("models", []) if m.get("name") == vision_model),
            None,
        )
        if selected_vm is not None:
            if "mmproj_loaded" in selected_vm:
                vision_mmproj_loaded = bool(selected_vm["mmproj_loaded"])
            else:
                vision_mmproj_loaded = True

    steps = [
        {
            "id": "probe-ollama",
            "title": "Ollama (127.0.0.1:11434)",
            "status": "done" if ollama_res["reachable"] else "pending",
            "detail": f"{len(ollama_res['models'])} models" if ollama_res["reachable"] else "offline",
        },
        {
            "id": "probe-lmstudio",
            "title": "LM Studio (127.0.0.1:1234)",
            "status": "done" if lms_res["reachable"] else "pending",
            "detail": f"{len(lms_res['models'])} models" if lms_res["reachable"] else "offline",
        },
    ]
    if vllm_res.get("reachable") or vllm_url is not None:
        steps.append(
            {
                "id": "probe-vllm",
                "title": "vLLM (127.0.0.1:8000)",
                "status": "done" if vllm_res["reachable"] else "pending",
                "detail": f"{len(vllm_res['models'])} models" if vllm_res["reachable"] else "offline",
            }
        )
    if llamacpp_res.get("reachable") or llamacpp_url is not None:
        steps.append(
            {
                "id": "probe-llamacpp",
                "title": "llama.cpp (127.0.0.1:8080)",
                "status": "done" if llamacpp_res["reachable"] else "pending",
                "detail": f"{len(llamacpp_res['models'])} models" if llamacpp_res["reachable"] else "offline",
            }
        )
    if jan_res.get("reachable") or jan_url is not None:
        steps.append(
            {
                "id": "probe-jan",
                "title": "Jan (127.0.0.1:1337)",
                "status": "done" if jan_res["reachable"] else "pending",
                "detail": f"{len(jan_res['models'])} models" if jan_res["reachable"] else "offline",
            }
        )
    steps.append(
        {
            "id": "classify-slots",
            "title": "Chat / Embed / Vision & num_ctx check",
            "status": "done" if chat_model or embed_model or vision_model else "pending",
            "detail": f"ctx={effective_ctx}" if effective_ctx else "",
        }
    )

    return {
        "detected_any": bool(reachable_runtimes),
        "runtime_state": LocalModelAdvisor.state(ollama_res),
        "runtimes": runtimes,
        "recommended": {
            "runtime": primary["id"] if primary else "",
            "label": primary["label"] if primary else "",
            "base_url": primary["base_url"] if primary else "",
            "binding": primary["binding"] if primary else "",
            "chat_model": chat_model,
            "capability_profile": chat_capability_profile,
            "verified_16k": bool(
                chat_model
                and primary
                and any(
                    m["name"] == chat_model and m.get("verified_16k") for m in primary["models"]
                )
            ),
            "embed_model": embed_model,
            "embed_dimension": embed_dimension,
            "vision_model": vision_model,
            "vision_runtime": vision_runtime_meta["id"] if vision_runtime_meta else "",
            "vision_base_url": vision_runtime_meta["base_url"] if vision_runtime_meta else "",
            "vision_binding": vision_runtime_meta["binding"] if vision_runtime_meta else "",
            "vision_mmproj_loaded": vision_mmproj_loaded,
            "effective_num_ctx": effective_ctx,
            "low_context_warning": low_ctx_warning,
            "ctx_upgrade_hint": ctx_hint,
        },
        "steps": steps,
    }


def _empty_silent_discovery() -> dict[str, Any]:
    return {
        "probed": False,
        "cached": False,
        "detected_any": False,
        "probed_at_ms": 0,
        "runtimes": [],
        "recommended_runtime": "",
        "recommended_model": "",
        "recommended_base_url": "",
        "recommended_binding": "",
    }


def get_cached_silent_discovery() -> dict[str, Any]:
    """Return cached silent local runtime discovery if fresh (< 60s), else unprobed stub."""
    now = time.monotonic()
    with _silent_discovery_lock:
        if (
            _silent_discovery_cache is not None
            and (now - _silent_discovery_at) < _SILENT_DISCOVERY_TTL_S
        ):
            return {**_silent_discovery_cache, "cached": True}
    return _empty_silent_discovery()


async def run_silent_local_discovery(*, force: bool = False) -> dict[str, Any]:
    """Lightweight loopback-only local discovery (Ollama/LM Studio/Jan, 250ms/endpoint, 350ms cap)."""
    global _silent_discovery_cache, _silent_discovery_at
    if not force:
        cached = get_cached_silent_discovery()
        if cached.get("probed"):
            return cached

    ollama_origin = validate_loopback_runtime_url(
        DEFAULT_OLLAMA_URL, DEFAULT_OLLAMA_URL
    ).removesuffix("/v1")
    lms_base = validate_loopback_runtime_url(DEFAULT_LMSTUDIO_URL, DEFAULT_LMSTUDIO_URL)
    jan_base = validate_loopback_runtime_url(DEFAULT_JAN_URL, DEFAULT_JAN_URL)

    async def _probe_all() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        async with httpx.AsyncClient(
            timeout=_SILENT_DISCOVERY_ENDPOINT_TIMEOUT_S, trust_env=False
        ) as client:
            return await asyncio.gather(
                _probe_ollama(client, ollama_origin, lightweight=True),
                _probe_lmstudio(client, lms_base),
                _probe_jan(client, jan_base),
            )

    try:
        ollama_res, lms_res, jan_res = await asyncio.wait_for(
            _probe_all(), timeout=_SILENT_DISCOVERY_TOTAL_TIMEOUT_S
        )
    except (asyncio.TimeoutError, Exception):
        ollama_res = {
            "id": "ollama",
            "label": "Ollama",
            "base_url": f"{ollama_origin}/v1",
            "binding": "ollama",
            "reachable": False,
            "models": [],
        }
        lms_res = {
            "id": "lmstudio",
            "label": "LM Studio",
            "base_url": lms_base,
            "binding": "lm_studio",
            "reachable": False,
            "models": [],
        }
        jan_res = {
            "id": "jan",
            "label": "Jan",
            "base_url": jan_base,
            "binding": "openai",
            "reachable": False,
            "models": [],
        }

    items = [
        {
            "id": rt["id"],
            "label": rt["label"],
            "base_url": rt["base_url"],
            "binding": rt.get("binding") or rt["id"],
            "reachable": bool(rt.get("reachable")),
            "models": [
                str(m.get("name") or "")
                for m in rt.get("models", [])
                if isinstance(m, dict) and m.get("name")
            ],
        }
        for rt in (ollama_res, lms_res, jan_res)
    ]
    reachable = [item for item in items if item["reachable"]]
    recommended = next((item for item in reachable if item["models"]), None) or (
        reachable[0] if reachable else None
    )
    snapshot: dict[str, Any] = {
        "probed": True,
        "cached": False,
        "detected_any": bool(reachable),
        "probed_at_ms": int(time.time() * 1000),
        "runtimes": items,
        "recommended_runtime": recommended["id"] if recommended else "",
        "recommended_model": (
            recommended["models"][0] if (recommended and recommended["models"]) else ""
        ),
        "recommended_base_url": recommended["base_url"] if recommended else "",
        "recommended_binding": recommended["binding"] if recommended else "",
    }
    with _silent_discovery_lock:
        _silent_discovery_cache = dict(snapshot)
        _silent_discovery_at = time.monotonic()
    return snapshot


MODEL_FOOTPRINTS = {"qwen2.5:3b": 2 * GIB, "qwen2.5:7b": 5 * GIB, "qwen2.5:14b": 10 * GIB}


def required_model_disk_bytes(download_bytes: int) -> int:
    """Leave room for both the downloaded layers and their staged copy."""
    return 2 * download_bytes + 2 * GIB


def model_disk_available() -> int | None:
    location = Path(os.environ.get("OLLAMA_MODELS") or Path.home() / ".ollama" / "models")
    try:
        while not location.exists() and location != location.parent:
            location = location.parent
        return shutil.disk_usage(location).free
    except OSError:
        return None


def recommend_local_model_for_hardware(
    ram_gb: float | None = None,
    cpu_cores: int | None = None,
    gpu_vram_gb: float | None = None,
) -> dict[str, Any]:
    """Recommend an appropriate free local Ollama model based on actual machine RAM, CPU & GPU VRAM."""
    ram_observed = True
    if ram_gb is None or gpu_vram_gb is None:
        report = get_hardware_report(get_runtime_home())
        memory = report["memory"]
        if ram_gb is None:
            capacity = memory["installed_bytes"] or memory["total_bytes"]
            ram_observed = bool(capacity)
            ram_gb = capacity / GIB if capacity else 8.0
        if gpu_vram_gb is None:
            gpu_vram_gb = (
                max(
                    (
                        gpu["total_bytes"] or 0
                        for gpu in report["gpus"]
                        if gpu["memory_kind"] == "dedicated"
                    ),
                    default=0,
                )
                / GIB
            )
    else:
        report = {}
    system = report.get("system") or {}
    unified = system.get("os") == "Darwin" and str(system.get("architecture", "")).lower() in {
        "arm64",
        "aarch64",
    }
    if unified:
        gpu_vram_gb = max(float(gpu_vram_gb or 0), float(ram_gb or 0) * 0.7)
    total_ram = float(ram_gb)
    vram = float(gpu_vram_gb)
    cores = int(cpu_cores) if cpu_cores is not None else (os.cpu_count() or 4)
    has_gpu = vram >= 4.0

    if total_ram <= 10.5 or (not has_gpu and total_ram <= 16.5):
        tier = "compact"
        model = "qwen2.5:3b"
        if has_gpu:
            summary_zh = f"检测到约 {total_ram:.0f} GB 内存 / {vram:.0f} GB 显存（{cores} 核）：推荐轻量高速免费模型 `qwen2.5:3b`。"
            summary_en = f"Detected ~{total_ram:.0f} GB RAM / {vram:.0f} GB VRAM ({cores} cores): recommended fast free model `qwen2.5:3b`."
        else:
            summary_zh = f"检测到约 {total_ram:.0f} GB 内存（{cores} 核，未检测到独立 GPU）：为防纯 CPU 卡顿，推荐轻量 `qwen2.5:3b`（适合日常制卡与问答）。"
            summary_en = f"Detected ~{total_ram:.0f} GB RAM ({cores} cores, CPU-only): recommending lightweight `qwen2.5:3b` to keep inference responsive without a discrete GPU."
    elif not has_gpu or vram < 10.0 or total_ram <= 22.0:
        tier = "balanced"
        model = "qwen2.5:7b"
        if has_gpu:
            summary_zh = f"检测到约 {total_ram:.0f} GB 内存 / {vram:.0f} GB 显存（{cores} 核）：推荐中英均衡免费模型 `qwen2.5:7b`，备考问答与制卡兼顾。"
            summary_en = f"Detected ~{total_ram:.0f} GB RAM / {vram:.0f} GB VRAM ({cores} cores): recommended balanced free model `qwen2.5:7b`."
        else:
            summary_zh = f"检测到约 {total_ram:.0f} GB 内存（{cores} 核，纯 CPU 模式）：已自动避免推荐卡顿的 14B，改推均衡 `qwen2.5:7b`（纯 CPU 生成约 5–12 字/秒）。"
            summary_en = f"Detected ~{total_ram:.0f} GB RAM ({cores} cores, CPU-only): capped at `qwen2.5:7b` (avoiding slow 14B on CPU-only laptops)."
    else:
        tier = "performance"
        model = "qwen2.5:14b"
        summary_zh = f"检测到约 {total_ram:.0f} GB 内存 / {vram:.0f} GB 独立显存（{cores} 核）：推荐高精免费模型 `qwen2.5:14b`，复杂推导与长文表现更强。"
        summary_en = f"Detected ~{total_ram:.0f} GB RAM / {vram:.0f} GB VRAM ({cores} cores): recommended high-accuracy free model `qwen2.5:14b`."
    disk = model_disk_available()
    estimate = MODEL_FOOTPRINTS[model]
    if unified:
        summary_zh = f"检测到 {total_ram:.0f} GiB 统一内存，按 70% 估算可用于模型的内存为 {vram:.1f} GiB。建议使用 {model}。"
        summary_en = f"With {total_ram:.0f} GiB of unified memory, the estimated 70% available to the model is {vram:.1f} GiB. Recommended model: {model}."
    return {
        "ram_gb": round(total_ram, 1),
        "gpu_vram_gb": round(vram, 1),
        "ram_observed": ram_observed,
        "has_discrete_gpu": has_gpu and not unified,
        "memory_basis": "apple_unified_70pct" if unified else "dedicated" if has_gpu else "system",
        "disk_available_bytes": disk,
        "estimated_download_bytes": estimate,
        "disk_sufficient": disk is not None and disk >= required_model_disk_bytes(estimate),
        "cpu_cores": cores,
        "tier": tier,
        "recommended_model": model,
        "capability_profile": infer_model_capability_profile(model),
        "pull_command": f"ollama pull {model}",
        "ollama_download_url": "https://ollama.com/download",
        "summary_zh": summary_zh,
        "summary_en": summary_en,
    }


class LocalModelAdvisor:
    """Project capability-probed local runtimes into the first-run and settings views."""

    @staticmethod
    def state(ollama):
        if ollama.get("reachable"):
            return (
                "running_ready"
                if any("chat" in m["slots"] for m in ollama.get("models", ()))
                else "running_empty"
            )
        return "installed_stopped" if shutil.which("ollama") else "not_installed"

    def first_run(self, *, probe=False):
        resources = recommend_local_model_for_hardware()
        result = {
            "hardware": resources,
            "runtimes": [],
            "ready_for_one_click": False,
            "ready_model": "",
            "ready_runtime": "",
            "ready_base_url": "",
            "runtime_state": None,
            "probed": probe,
        }
        if not probe:
            return result
        report = asyncio.run(probe_local_runtimes())
        rec = report["recommended"]
        runtimes = [
            {**row, "models": [model["name"] for model in row["models"]]}
            for row in report["runtimes"]
        ]
        result.update(
            runtimes=runtimes,
            runtime_state=report["runtime_state"],
            ready_for_one_click=bool(rec["chat_model"]),
            ready_model=rec["chat_model"],
            ready_runtime=rec["runtime"],
            ready_base_url=rec["base_url"],
            verified_16k=rec["verified_16k"],
        )
        return result
