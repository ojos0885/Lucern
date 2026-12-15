"""Three-tier model capability & thinking-budget resolution (M10 + Slice F3).

Deterministic 5-tier model resolution:
  L1: User catalog overrides (model_catalog capabilities / tier_override)
  L2: Empirical cloud-benchmarked Model Hub table (model_hub_capabilities.json)
  L3: Live local runtime probe info (parameter_size, effective_num_ctx)
  L4: Deterministic static heuristics (MoE active-param parsing, cloud/local rules)
  L5: Runtime hysteresis circuit breaker (N=5 sliding window, 30-min half-open)

Also hosts ``ThinkBudgetPolicy`` (absorbing Slice F3 query think classification)
and ``load_local_compact_prompts()`` for 7B-14B compact prompt packs.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import threading
import time
from typing import Any, Literal

from deeptutor.services.llm.capabilities import (
    catalog_capability_override,
    supports_tools,
)
from deeptutor.services.llm.local_concurrency import is_local_llm_target

logger = logging.getLogger(__name__)

ModelTier = Literal["frontier", "mid", "local_7b_14b"]
TIER_FRONTIER: ModelTier = "frontier"
TIER_MID: ModelTier = "mid"
TIER_LOCAL: ModelTier = "local_7b_14b"

QueryThinkClass = Literal[
    "fact_lookup",
    "concept_explain",
    "derivation_proof",
    "cross_chapter_macro",
]

_MAX_HUB_BYTES = 131_072
_HUB_SCHEMA_VERSION = "lucern.model_hub_capabilities.v1"
_SUPPORTED_HUB_SCHEMA_VERSIONS: frozenset[str] = frozenset(
    {
        "lucern.model_hub_capabilities.v1",
        "lucern.model_hub_capabilities.v2",
        "lucern.model_hub_capabilities.v3",
    }
)

_PROMPTS_PATH = Path(__file__).resolve().with_name("local_compact_prompts.yaml")
_DEFAULT_HUB_PATH = Path(__file__).resolve().parents[1] / "config" / "model_hub_capabilities.json"

_prompts_lock = threading.RLock()
_prompts_cache: tuple[int, dict[str, Any]] | None = None

_hub_lock = threading.RLock()
_hub_cache: dict[str, tuple[int, dict[str, Any] | None]] = {}
_hub_warned: set[tuple[str, str]] = set()

# MoE & parameter-size regexes (active params first)
_MOE_ACTIVE_RE = re.compile(
    r"(?:-a|active[-_]?)(\d+(?:\.\d+)?)b(?:\b|[-_/:.])",
    re.IGNORECASE,
)
_MOE_EXPERTS_RE = re.compile(
    r"(?:^|[:_\-/\s])(\d+)x(\d+(?:\.\d+)?)b(?:\b|[-_/:.])",
    re.IGNORECASE,
)
_PARAM_SIZE_RE = re.compile(
    r"(?:^|[:_\-/\s])(\d+(?:\.\d+)?)\s*b(?:\b|[-_/:.])",
    re.IGNORECASE,
)
_LOW_BIT_QUANT_RE = re.compile(r"(?:^|[-_/:.])q[23](?:$|[-_/:.kmxs0-9])", re.IGNORECASE)

_REASONING_MODEL_RE = re.compile(
    r"(?:deepseek[-_]?r1|deepseek[-_]?reasoner|deepseek-v4(?:\.\d+)?(?:[-_/:.]|$)|"
    r"gemini-4(?:[-_/:.]|$)|qwq|qwen3[-_.:/].*think|"
    r"[-_/:.]r1(?:$|[-_/:.0-9])|(?:^|[-_/:.])o[134](?:[-_]|$)|reasoner|thinking)",
    re.IGNORECASE,
)
# Models whose reasoning intensity must stay at least ``medium`` (never downgraded
# to ``low`` / ``minimal`` / ``none``); budget starvation is solved via headroom.
_MEDIUM_MIN_REASONING_RE = re.compile(
    r"(?:^|[-_/:.])(?:gemini-4|deepseek-v4(?:\.\d+)?)(?:$|[-_/:.])",
    re.IGNORECASE,
)
_QWEN3_HYBRID_RE = re.compile(
    r"qwen3(?![-_]?embedding)(?:$|[-_/:.0-9])",
    re.IGNORECASE,
)
_INSTRUCT_TOKEN_RE = re.compile(r"(?:^|[-_/:.])instruct(?:$|[-_/:.])", re.IGNORECASE)

# Tier L4 cloud/model family matchers (MID checked before FRONTIER so -mini/-flash/-haiku win)
_MID_MODEL_RE = re.compile(
    r"(?:-(?:mini|nano|haiku|flash)\b|"
    r"(?:^|[-_/:.])(?:qwen-?plus|qwen-?turbo|deepseek-chat|deepseek-v4(?:\.\d+)?-flash|"
    r"glm-4|minimax-m2\.?[57])(?:$|[-_/:.]))",
    re.IGNORECASE,
)
_FRONTIER_MODEL_RE = re.compile(
    r"(?:^|[-_/:.])(?:gpt-5|gpt-4\.1|gpt-4o|o1|o3|o4|claude-opus|claude-sonnet-[45]|"
    r"gemini-2\.5-pro|gemini-3|gemini-4|deepseek-reasoner|deepseek-v3\.2|deepseek-v4(?:\.\d+)?-pro|"
    r"qwen-max|qwen3\.8-max|glm-5|minimax-m3)(?:$|[-_/:.])",
    re.IGNORECASE,
)

# Query classification regexes (Slice F3)
_NON_THINKING_PREFERENCE: tuple[str, ...] = ("none", "minimal", "low")
_EXPLAIN_PREFERENCE: tuple[str, ...] = ("none", "minimal", "low", "adaptive")
_REASONING_PREFERENCE: tuple[str, ...] = ("medium", "high", "adaptive", "low")

_MACRO_RE = re.compile(
    r"跨章节|跨章|全书|整本书|整体脉络|知识体系|章节对比|对比.{0,12}章|"
    r"总结全文|全文总结|全局|所有材料|全部资料|全部文档|"
    r"\b(?:across\s+chapters|whole\s+book|entire\s+book|compare\s+(?:all\s+)?chapters|"
    r"overall\s+structure|proof\s+chain)\b",
    re.IGNORECASE,
)
_SKIP_PROOF_RE = re.compile(
    r"(?:无需|无须|不必|不用|不要|不需要|省略)(?:提供|给出|详细)?(?:证明|推导|论证)|"
    r"(?:证明|推导)(?:在|位于)(?:哪|第几)|"
    r"\b(?:without|skip|omit|no)\s+(?:a\s+|the\s+)?(?:proof|derivation)\b|"
    r"\bwhere\s+is\s+(?:the\s+)?(?:proof|derivation)\b",
    re.IGNORECASE,
)
_DERIVATION_RE = re.compile(
    r"证明|求证|严谨证明|推导并证明|\b(?:prove[ds]?|proof)\b",
    re.IGNORECASE,
)
_FACT_LOOKUP_RE = re.compile(
    r"第\s*\d+\s*页|p\.\s*\d+|页码|哪一?[章节页]|第几页|定义是什么|什么叫|什么是|"
    r"术语|公式号|式\s*[（(]\s*\d|数值|多少|翻译|"
    r"\b(?:translate|definition\s+of|what\s+is|which\s+page|page\s+\d+|"
    r"formula\s+\d+|equation\s+\d+|eq\.\s*\(?\d+|value\s+of|where\s+is)\b",
    re.IGNORECASE,
)

_DEFAULT_PROMPTS: dict[str, Any] = {
    "version": 1,
    "thinking_json_guard": {
        "en": "Keep internal reasoning under 120 words. Output strictly valid JSON matching the requested schema.",
        "zh": "将内部推理控制在120字以内，严格输出符合模式要求的合法 JSON。",
    },
    "tail_language_anchor": {
        "en": "Respond in the user's requested language (English) and follow all constraints.",
        "zh": "请严格使用中文回答，并遵守所有约束条件。",
    },
    "r1_checkpoint_nudge": {
        "en": "Previous step exhausted the thinking budget before completing a valid action. Do not repeat deliberation; immediately emit the final tool call or concise answer now.",
        "zh": "上一步思考耗时过长导致输出被截断，未完成有效操作。请勿重复推导，立即直接输出最终工具调用或简明答案。",
    },
    "local_repair_template": {
        "en": (
            "Fix the invalid JSON below to match the schema. Return ONLY valid JSON.\n"
            "Schema fields: {schema_skeleton}\n"
            "Validation error: {validation_errors}\n"
            "Broken output:\n{broken_snippet}"
        ),
        "zh": (
            "请修复下方不合法的 JSON 使其符合模式要求，仅输出合法 JSON。\n"
            "模式字段: {schema_skeleton}\n"
            "校验错误: {validation_errors}\n"
            "待修复输出:\n{broken_snippet}"
        ),
    },
    "heavy_capabilities": {},
}


@dataclass(frozen=True)
class ModelTierProfile:
    """Resolved runtime capability and budget tier for a model."""

    tier: ModelTier
    legacy_router_tier: str
    probe_tier_key: str
    is_reasoning: bool
    is_compact_sub7b: bool
    is_local_runtime: bool
    orphan_close_think_guard: bool
    supports_hybrid_thinking_toggle: bool
    disable_thinking_for_json: bool
    effective_ctx: int
    tool_surface: Literal["full", "minimal", "json_only"]
    max_concurrency: int
    max_schema_depth: int
    max_repairs: int
    demoted_from: ModelTier | None = None
    source: str = "L4_heuristic"
    hub_guards: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ThinkBudgetDecision:
    """Resolved thinking effort, output token budget, and Watchdog thresholds."""

    query_think_class: QueryThinkClass
    reasoning_effort: str | None
    max_tokens: int
    payload_reserve: int
    soft_ratio: float
    hard_ratio: float
    strict_payload_reserve: bool
    thinking_guard_hint: str
    tier_profile: ModelTierProfile


def load_local_compact_prompts() -> dict[str, Any]:
    """Load the static SkillOpt compact prompt pack (cached by mtime_ns)."""
    global _prompts_cache
    with _prompts_lock:
        if not _PROMPTS_PATH.is_file():
            return dict(_DEFAULT_PROMPTS)
        try:
            mtime_ns = _PROMPTS_PATH.stat().st_mtime_ns
            if _prompts_cache is not None and _prompts_cache[0] == mtime_ns:
                return _prompts_cache[1]
            import yaml

            raw_text = _PROMPTS_PATH.read_text(encoding="utf-8")
            parsed = yaml.safe_load(raw_text)
            if isinstance(parsed, dict):
                merged = dict(_DEFAULT_PROMPTS)
                merged.update(parsed)
                _prompts_cache = (mtime_ns, merged)
                return merged
        except Exception as exc:  # noqa: BLE001
            logger.debug("Failed to load local_compact_prompts.yaml: %s", exc)
        return dict(_DEFAULT_PROMPTS)


def _parse_effective_billions(model: str, parameter_size: str = "") -> tuple[float | None, bool]:
    """Parse active parameter count (in billions) and MoE flag."""
    for raw in (parameter_size, model):
        text = str(raw or "").strip()
        if not text:
            continue
        m_active = _MOE_ACTIVE_RE.search(text)
        if m_active:
            try:
                return float(m_active.group(1)), True
            except ValueError:
                pass
        m_experts = _MOE_EXPERTS_RE.search(text)
        if m_experts:
            try:
                return float(m_experts.group(2)), True
            except ValueError:
                pass
        m_plain = _PARAM_SIZE_RE.search(text)
        if m_plain:
            try:
                return float(m_plain.group(1)), False
            except ValueError:
                pass
    return None, False


def _warn_hub_once(path_str: str, reason: str, message: str) -> None:
    key = (path_str, reason)
    if key in _hub_warned:
        return
    _hub_warned.add(key)
    logger.warning(message)


def load_model_hub_capabilities(path: Path | None = None) -> dict[str, Any] | None:
    """Load and SHA256-verify ``model_hub_capabilities.json`` (<= 128 KB, cached)."""
    target = path or _DEFAULT_HUB_PATH
    path_str = str(target)
    with _hub_lock:
        if not target.is_file():
            return None
        try:
            st = target.stat()
        except OSError:
            return None
        cached = _hub_cache.get(path_str)
        if cached is not None and cached[0] == st.st_mtime_ns:
            return cached[1]

        if st.st_size > _MAX_HUB_BYTES:
            _warn_hub_once(
                path_str,
                "oversize",
                f"Model Hub file {path_str} exceeds {_MAX_HUB_BYTES}B ({st.st_size}B); ignoring.",
            )
            _hub_cache[path_str] = (st.st_mtime_ns, None)
            return None

        try:
            raw = target.read_text(encoding="utf-8")
            data = json.loads(raw)
        except Exception as exc:  # noqa: BLE001
            _warn_hub_once(path_str, "corrupt_json", f"Invalid Model Hub JSON at {path_str}: {exc}")
            _hub_cache[path_str] = (st.st_mtime_ns, None)
            return None

        if not isinstance(data, dict) or data.get("schema_version") not in _SUPPORTED_HUB_SCHEMA_VERSIONS:
            _warn_hub_once(path_str, "bad_schema", f"Model Hub schema mismatch at {path_str}; ignoring.")
            _hub_cache[path_str] = (st.st_mtime_ns, None)
            return None

        recorded_sha = str(data.get("sha256") or "").strip().lower()
        canonical_payload = {k: v for k, v in data.items() if k != "sha256"}
        canonical_bytes = json.dumps(
            canonical_payload,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
        ).encode("utf-8")
        expected_sha = hashlib.sha256(canonical_bytes).hexdigest().lower()
        if not recorded_sha or recorded_sha != expected_sha:
            _warn_hub_once(
                path_str,
                "sha256_mismatch",
                f"Model Hub SHA256 mismatch at {path_str}; falling back to L3/L4.",
            )
            _hub_cache[path_str] = (st.st_mtime_ns, None)
            return None

        _hub_cache[path_str] = (st.st_mtime_ns, data)
        return data


def _normalize_hub_token(name: str) -> str:
    s = str(name or "").strip().lower()
    s = re.sub(r"\([^)]*\)", "", s).strip()
    if "/" in s:
        s = s.rsplit("/", 1)[-1]
    s = re.sub(r"\.gguf$", "", s)
    s = re.sub(r"[-_]imatrix\b", "", s)
    s = s.replace("qwen2.5", "qwen25").replace("qwen3.5", "qwen35")
    s = re.sub(r"[:_\s]+", "-", s).strip("-")
    return s


def match_hub_model_entry(hub: dict[str, Any], model: str) -> dict[str, Any] | None:
    """Match *model* against verified Model Hub entries."""
    if not isinstance(hub, dict) or not model:
        return None
    models = hub.get("models")
    if not isinstance(models, dict) or not models:
        return None

    raw_lower = model.strip().lower()
    norm = _normalize_hub_token(model)
    norm_no_quant = re.sub(r"-(?:awq|gptq|gguf|fp8|bf16|q\d+(?:-[a-z0-9]+)*|q\d[a-z0-9_]*)$", "", norm)

    # 1. Exact slug or exact model string match
    for slug, entry in models.items():
        if not isinstance(entry, dict):
            continue
        slug_l = str(slug).strip().lower()
        entry_model_l = str(entry.get("model") or "").strip().lower()
        if raw_lower == slug_l or raw_lower == entry_model_l:
            return entry

    # 2. Family-specific disambiguation (e.g. qwen3:8b think vs nothink)
    if "qwen3" in norm and "8b" in norm:
        if "nothink" in norm or "instruct" in norm:
            if isinstance(models.get("qwen3-8b-nothink"), dict):
                return models["qwen3-8b-nothink"]
        if isinstance(models.get("qwen3-8b-think"), dict):
            return models["qwen3-8b-think"]

    if ("deepseek-r1" in norm or "r1-distill" in norm) and "7b" in norm:
        if isinstance(models.get("deepseek-r1-qwen-7b"), dict):
            return models["deepseek-r1-qwen-7b"]

    if "qwq" in norm and "32b" in norm:
        if isinstance(models.get("qwq-32b-awq"), dict):
            return models["qwq-32b-awq"]

    # 3. Normalized slug/model stem prefix/token matching
    for slug, entry in models.items():
        if not isinstance(entry, dict):
            continue
        slug_norm = _normalize_hub_token(str(slug))
        slug_base = re.sub(r"-(?:awq|gptq|gguf)$", "", slug_norm)
        entry_norm = _normalize_hub_token(str(entry.get("model") or ""))
        if norm_no_quant and (
            norm_no_quant == slug_norm
            or norm_no_quant == slug_base
            or norm_no_quant == entry_norm
            or entry_norm.startswith(norm_no_quant + "-")
        ):
            return entry
    return None


@dataclass
class _BreakerBucket:
    window: deque[tuple[bool, bool]] = field(default_factory=lambda: deque(maxlen=5))
    consecutive_failures: int = 0
    state: Literal["closed", "open", "half_open"] = "closed"
    tripped_at: float = 0.0
    demoted_steps: int = 0


class ModelTierCircuitBreaker:
    """Hysteresis circuit breaker (L5) that temporarily demotes unstable models."""

    _TIER_ORDER: tuple[ModelTier, ...] = (TIER_FRONTIER, TIER_MID, TIER_LOCAL)

    def __init__(
        self,
        *,
        window_size: int = 5,
        ttl_seconds: float = 1800.0,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self._window_size = max(1, int(window_size))
        self._ttl_seconds = float(ttl_seconds)
        self._clock = clock or time.monotonic
        self._lock = threading.RLock()
        self._buckets: dict[tuple[str, str, str], _BreakerBucket] = {}

    @staticmethod
    def _key(binding: str | None, base_url: str | None, model: str | None) -> tuple[str, str, str]:
        return (
            (binding or "").strip().lower(),
            (base_url or "").strip().rstrip("/").lower(),
            (model or "").strip().lower(),
        )

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()

    def record(
        self,
        binding: str | None,
        base_url: str | None,
        model: str | None,
        *,
        success: bool,
        truncated: bool = False,
    ) -> None:
        key = self._key(binding, base_url, model)
        with self._lock:
            bucket = self._buckets.get(key)
            if bucket is None:
                bucket = _BreakerBucket(window=deque(maxlen=self._window_size))
                self._buckets[key] = bucket

            bucket.window.append((bool(success), bool(truncated)))
            if bucket.state == "half_open":
                if success and not truncated:
                    bucket.state = "closed"
                    bucket.consecutive_failures = 0
                    bucket.demoted_steps = 0
                    bucket.window.clear()
                else:
                    bucket.state = "open"
                    bucket.tripped_at = self._clock()
                    bucket.consecutive_failures += 1
                    bucket.demoted_steps = min(2, max(1, bucket.demoted_steps))
                return

            if success and not truncated:
                bucket.consecutive_failures = 0
                return

            if not success:
                bucket.consecutive_failures += 1
            n = len(bucket.window)
            fail_rate = sum(1 for ok, _ in bucket.window if not ok) / n
            trunc_rate = sum(1 for _, tr in bucket.window if tr) / n
            if bucket.consecutive_failures >= 2 or (
                n >= self._window_size and (fail_rate >= 0.40 or trunc_rate >= 0.40)
            ):
                if bucket.state == "closed":
                    bucket.demoted_steps = 1
                else:
                    bucket.demoted_steps = min(2, max(1, bucket.demoted_steps + 1))
                bucket.state = "open"
                bucket.tripped_at = self._clock()

    def resolve_effective_tier(
        self,
        binding: str | None,
        base_url: str | None,
        model: str | None,
        base_tier: ModelTier,
    ) -> tuple[ModelTier, ModelTier | None, bool]:
        key = self._key(binding, base_url, model)
        with self._lock:
            bucket = self._buckets.get(key)
            if bucket is None or bucket.state == "closed":
                return base_tier, None, False
            if bucket.state == "open":
                elapsed = self._clock() - bucket.tripped_at
                if elapsed >= self._ttl_seconds:
                    bucket.state = "half_open"
                    return base_tier, None, True
                idx = self._TIER_ORDER.index(base_tier)
                new_idx = min(len(self._TIER_ORDER) - 1, idx + max(1, bucket.demoted_steps))
                demoted = self._TIER_ORDER[new_idx]
                return demoted, (base_tier if demoted != base_tier else None), False
            return base_tier, None, True


_GLOBAL_BREAKER = ModelTierCircuitBreaker()


def get_model_tier_circuit_breaker() -> ModelTierCircuitBreaker:
    """Return the process-wide L5 hysteresis circuit breaker."""
    return _GLOBAL_BREAKER


def _tier_defaults(tier: ModelTier, *, is_reasoning: bool) -> dict[str, Any]:
    if tier == TIER_FRONTIER:
        return {
            "legacy_router_tier": "T3_REASONING" if is_reasoning else "T2_BALANCED",
            "max_concurrency": 3,
            "max_schema_depth": 4,
            "max_repairs": 2,
            "effective_ctx": 32768,
        }
    if tier == TIER_MID:
        return {
            "legacy_router_tier": "T3_REASONING" if is_reasoning else "T1_FAST",
            "max_concurrency": 2,
            "max_schema_depth": 3,
            "max_repairs": 1,
            "effective_ctx": 16384,
        }
    return {
        "legacy_router_tier": "T0_LOCAL",
        "max_concurrency": 1,
        "max_schema_depth": 2,
        "max_repairs": 1,
        "effective_ctx": 8192,
    }


def _probe_tier_key(
    *,
    is_reasoning: bool,
    is_local_runtime: bool,
    billions: float | None,
    tier: ModelTier,
) -> str:
    if is_reasoning:
        if not is_local_runtime and billions is None:
            return "cloud_reasoning"
        if billions is None or billions < 12.0:
            return "reasoning_small_7b_8b"
        if billions < 24.0:
            return "reasoning_14b"
        return "reasoning_32b_plus"
    if not is_local_runtime and tier == TIER_FRONTIER:
        return "cloud_frontier"
    if billions is None:
        return "general_7b_8b" if is_local_runtime else "cloud_frontier"
    if billions <= 4.5:
        return "compact_3b"
    if billions < 12.0:
        return "general_7b_8b"
    if billions < 24.0:
        return "general_14b"
    return "general_32b_plus"


def resolve_model_tier(
    binding: str | None,
    model: str | None = None,
    *,
    base_url: str | None = None,
    metadata: dict[str, Any] | None = None,
    probe_info: dict[str, Any] | None = None,
    use_circuit_breaker: bool = True,
) -> ModelTierProfile:
    """Resolve the 5-tier ``ModelTierProfile`` for *(binding, model, base_url)*."""
    model_str = str(model or "").strip()
    model_lower = model_str.lower()
    binding_str = str(binding or "").strip()
    meta = metadata if isinstance(metadata, dict) else {}
    probe = probe_info if isinstance(probe_info, dict) else {}

    is_local_runtime = is_local_llm_target(binding_str or None, base_url)
    param_size = str(probe.get("parameter_size") or meta.get("parameter_size") or "").strip()
    billions, is_moe = _parse_effective_billions(model_str, param_size)

    is_reasoning = bool(_REASONING_MODEL_RE.search(model_str))
    enforces_medium_floor = bool(_MEDIUM_MIN_REASONING_RE.search(model_str))
    is_hybrid_qwen3 = bool(_QWEN3_HYBRID_RE.search(model_str)) and not bool(
        _INSTRUCT_TOKEN_RE.search(model_str)
    )
    supports_hybrid = is_hybrid_qwen3
    disable_thinking_for_json = (is_reasoning or is_hybrid_qwen3) and not enforces_medium_floor
    # Orphan </think> prefill recovery applies to local serving templates
    # (Ollama/vLLM/llama.cpp) or models explicitly flagged by L2 hub_guards.
    # Cloud APIs stream reasoning on dedicated native channels and must not
    # hold back visible streaming content until stream EOF.
    orphan_close_think_guard = bool(is_reasoning and is_local_runtime)
    is_low_bit_quant = bool(_LOW_BIT_QUANT_RE.search(model_lower))

    # --- L4: Deterministic static heuristics ---
    if is_moe and (billions is None or billions <= 20.0):
        tier: ModelTier = TIER_LOCAL
    elif billions is not None:
        if billions <= 20.0 and is_local_runtime:
            tier = TIER_LOCAL
        elif is_low_bit_quant and is_local_runtime:
            tier = TIER_LOCAL
        else:
            tier = TIER_MID
    elif _MID_MODEL_RE.search(model_lower):
        tier = TIER_MID
    elif _FRONTIER_MODEL_RE.search(model_lower):
        tier = TIER_FRONTIER
    elif is_local_runtime:
        tier = TIER_LOCAL
    else:
        tier = TIER_MID

    is_compact_sub7b = bool(billions is not None and billions <= 4.5)
    defaults = _tier_defaults(tier, is_reasoning=is_reasoning)
    effective_ctx = int(defaults["effective_ctx"])
    source = "L4_heuristic"

    # --- L3: Runtime probe refinement ---
    if probe:
        if probe.get("effective_num_ctx"):
            try:
                effective_ctx = max(1024, int(probe["effective_num_ctx"]))
            except (TypeError, ValueError):
                pass
        source = "L3_runtime_probe"

    # --- L2: Empirical Model Hub capability overlay ---
    hub_guards: dict[str, Any] = {}
    hub = load_model_hub_capabilities()
    if hub is not None and model_str:
        entry = match_hub_model_entry(hub, model_str)
        if entry is not None:
            source = "L2_model_hub"
            if isinstance(entry.get("is_reasoning"), bool):
                is_reasoning = bool(entry["is_reasoning"])
            guards = entry.get("recommended_guards")
            if isinstance(guards, dict):
                hub_guards = dict(guards)
                if "strip_orphan_close_think" in guards:
                    orphan_close_think_guard = bool(guards["strip_orphan_close_think"])
                if "force_disable_thinking_on_json" in guards:
                    disable_thinking_for_json = bool(guards["force_disable_thinking_on_json"])
                    if disable_thinking_for_json and is_hybrid_qwen3:
                        supports_hybrid = True

    # --- L1: User catalog overrides (highest static precedence) ---
    meta_caps = meta.get("capabilities") if isinstance(meta.get("capabilities"), dict) else {}
    cat_reasoning = catalog_capability_override(binding_str, model_str, "has_reasoning")
    if cat_reasoning is None and isinstance(meta_caps.get("reasoning"), bool):
        cat_reasoning = bool(meta_caps["reasoning"])
    if cat_reasoning is not None:
        is_reasoning = bool(cat_reasoning)
        if not is_reasoning and not is_hybrid_qwen3:
            orphan_close_think_guard = False
        source = "L1_catalog_override"

    tier_override = meta.get("tier_override")
    if tier_override in {TIER_FRONTIER, TIER_MID, TIER_LOCAL}:
        tier = tier_override  # type: ignore[assignment]
        source = "L1_catalog_override"

    # Determine tool surface (respecting L1 catalog override -> supports_tools -> L2 hub)
    cat_tools = catalog_capability_override(binding_str, model_str, "supports_tools")
    if cat_tools is None and isinstance(meta_caps.get("tools"), bool):
        cat_tools = bool(meta_caps["tools"])
    if cat_tools is False:
        tool_surface: Literal["full", "minimal", "json_only"] = "json_only"
        source = "L1_catalog_override"
    elif is_local_runtime and not supports_tools(binding_str or "ollama", model_str):
        tool_surface = "json_only"
    elif tier == TIER_LOCAL or hub_guards.get("prefer_trimmed_tool_schema"):
        tool_surface = "minimal"
    else:
        tool_surface = "full"

    # --- L5: Hysteresis circuit breaker ---
    demoted_from: ModelTier | None = None
    if use_circuit_breaker and model_str:
        effective_tier, demoted_from, _half_open = _GLOBAL_BREAKER.resolve_effective_tier(
            binding_str, base_url, model_str, tier
        )
        if effective_tier != tier:
            tier = effective_tier
            if tier == TIER_LOCAL and tool_surface == "full":
                tool_surface = "minimal"

    final_defaults = _tier_defaults(tier, is_reasoning=is_reasoning)
    probe_key = _probe_tier_key(
        is_reasoning=is_reasoning,
        is_local_runtime=is_local_runtime,
        billions=billions,
        tier=tier,
    )

    return ModelTierProfile(
        tier=tier,
        legacy_router_tier=final_defaults["legacy_router_tier"],
        probe_tier_key=probe_key,
        is_reasoning=is_reasoning,
        is_compact_sub7b=is_compact_sub7b,
        is_local_runtime=is_local_runtime,
        orphan_close_think_guard=orphan_close_think_guard,
        supports_hybrid_thinking_toggle=supports_hybrid,
        disable_thinking_for_json=disable_thinking_for_json,
        effective_ctx=effective_ctx,
        tool_surface=tool_surface,
        max_concurrency=int(final_defaults["max_concurrency"]),
        max_schema_depth=int(final_defaults["max_schema_depth"]),
        max_repairs=int(final_defaults["max_repairs"]),
        demoted_from=demoted_from,
        source=source,
        hub_guards=hub_guards,
    )


def _maybe_calibrator_think_class(
    query: str,
    *,
    metadata: dict[str, Any] | None = None,
    has_sources: bool = False,
) -> QueryThinkClass | None:
    """Optional calibrator_bus hook (zero overhead/noise when artifact absent)."""
    artifact = (os.getenv("DEEPTUTOR_THINK_BUDGET_CALIBRATOR_PATH") or "").strip()
    if not artifact:
        return None
    path = Path(artifact)
    if not path.is_file():
        return None
    try:
        from deeptutor.services.calibrator_bus.loader import get_calibrator_bus

        decision = get_calibrator_bus().predict(
            "think_budget",
            regime="default",
            features={
                "query_chars": float(len(query)),
                "has_sources": 1.0 if has_sources else 0.0,
                "has_macro": 1.0 if _MACRO_RE.search(query) else 0.0,
                "has_derivation": 1.0 if _DERIVATION_RE.search(query) else 0.0,
                "has_fact_lookup": 1.0 if _FACT_LOOKUP_RE.search(query) else 0.0,
                "is_page_lookup": 1.0 if (metadata or {}).get("pedagogy_stage") == "direct" else 0.0,
            },
            path=path,
        )
        if not decision.used_fallback and decision.label in {
            "fact_lookup",
            "concept_explain",
            "derivation_proof",
            "cross_chapter_macro",
        }:
            return decision.label  # type: ignore[return-value]
    except Exception:  # noqa: BLE001
        return None
    return None


class ThinkBudgetPolicy:
    """Unified 0-token query-to-reasoning-effort and turn budget policy."""

    @staticmethod
    def classify_query_think_class(
        query: str,
        *,
        metadata: dict[str, Any] | None = None,
        has_sources: bool = False,
    ) -> QueryThinkClass:
        text = str(query or "").strip()
        if not text:
            return "fact_lookup"

        calibrated = _maybe_calibrator_think_class(
            text, metadata=metadata, has_sources=has_sources
        )
        if calibrated is not None:
            return calibrated

        if _MACRO_RE.search(text):
            return "cross_chapter_macro"

        stripped = _SKIP_PROOF_RE.sub(" ", text)
        if _DERIVATION_RE.search(stripped):
            return "derivation_proof"

        if _FACT_LOOKUP_RE.search(text):
            return "fact_lookup"

        return "concept_explain"

    @staticmethod
    def lowest_non_thinking_effort(
        binding: str | None,
        model: str | None,
        *,
        metadata: dict[str, Any] | None = None,
    ) -> str | None:
        if _MEDIUM_MIN_REASONING_RE.search(str(model or "")):
            return "medium"
        from deeptutor.services.model_selection.reasoning import supported_reasoning_efforts

        options = supported_reasoning_efforts(
            str(binding or ""),
            str(model or ""),
            metadata=metadata,
        )
        if not options:
            return None
        return next((level for level in _NON_THINKING_PREFERENCE if level in options), None)

    @classmethod
    def resolve_auto_reasoning_effort(
        cls,
        query: str,
        binding: str | None = None,
        model: str | None = None,
        explicit_effort: str | None = None,
        *,
        metadata: dict[str, Any] | None = None,
        model_metadata: dict[str, Any] | None = None,
        has_sources: bool = False,
    ) -> str | None:
        enforces_medium_floor = bool(_MEDIUM_MIN_REASONING_RE.search(str(model or "")))
        if explicit_effort is not None:
            normalized = str(explicit_effort).strip()
            if normalized and normalized.lower() != "auto":
                if enforces_medium_floor and normalized.lower() in {"none", "minimal", "minimum", "low"}:
                    return "medium"
                return normalized

        from deeptutor.services.model_selection.reasoning import supported_reasoning_efforts

        options = supported_reasoning_efforts(
            str(binding or ""),
            str(model or ""),
            metadata=model_metadata,
        )
        if not options:
            return "medium" if enforces_medium_floor else None

        think_class = cls.classify_query_think_class(
            query, metadata=metadata, has_sources=has_sources
        )
        if think_class == "fact_lookup":
            chosen = cls.lowest_non_thinking_effort(binding, model, metadata=model_metadata)
        else:
            explicit_deep = bool(
                (metadata and (metadata.get("deep_reasoning") or metadata.get("enable_thinking")))
                or "[深度推演]" in str(query or "")
            )
            if think_class == "cross_chapter_macro" or explicit_deep:
                chosen = next(
                    (level for level in _REASONING_PREFERENCE if level in options),
                    options[-1],
                )
            else:
                chosen = next(
                    (level for level in _EXPLAIN_PREFERENCE if level in options),
                    options[0],
                )
        if enforces_medium_floor and (
            not chosen or chosen.lower() in {"none", "minimal", "minimum", "low"}
        ):
            return "medium"
        return chosen

    @classmethod
    def resolve_turn_budget(
        cls,
        query: str,
        binding: str | None,
        model: str | None,
        *,
        task_mode: Literal["chat", "heavy_tool", "structured_json"] = "chat",
        requested_max_tokens: int = 4096,
        explicit_effort: str | None = None,
        base_url: str | None = None,
        metadata: dict[str, Any] | None = None,
        model_metadata: dict[str, Any] | None = None,
        has_sources: bool = False,
        is_r1_retry: bool = False,
        visualizer_mode: bool = False,
        language: str = "en",
    ) -> ThinkBudgetDecision:
        tier_profile = resolve_model_tier(
            binding,
            model,
            base_url=base_url,
            metadata=model_metadata or metadata,
        )
        q_class = cls.classify_query_think_class(
            query, metadata=metadata, has_sources=has_sources
        )
        lang_key = "zh" if str(language or "").lower().startswith("zh") else "en"
        prompts = load_local_compact_prompts()
        guard_map = prompts.get("thinking_json_guard") if isinstance(prompts, dict) else {}
        guard_text = str((guard_map or {}).get(lang_key) or (guard_map or {}).get("en") or "")

        max_tokens = max(1, int(requested_max_tokens))
        thinking_guard_hint = ""

        if task_mode == "structured_json":
            soft_ratio = 0.55
            hard_ratio = 0.72
            strict_payload_reserve = True
            payload_reserve = 768
            if tier_profile.supports_hybrid_thinking_toggle:
                effort = cls.lowest_non_thinking_effort(
                    binding, model, metadata=model_metadata
                )
            elif tier_profile.is_reasoning:
                max_tokens = max(max_tokens, 2048)
                effort = (
                    cls.lowest_non_thinking_effort(binding, model, metadata=model_metadata)
                    if tier_profile.disable_thinking_for_json
                    else cls.resolve_auto_reasoning_effort(
                        query,
                        binding=binding,
                        model=model,
                        explicit_effort=explicit_effort,
                        metadata=metadata,
                        model_metadata=model_metadata,
                        has_sources=has_sources,
                    )
                )
                thinking_guard_hint = guard_text
            else:
                effort = cls.lowest_non_thinking_effort(
                    binding, model, metadata=model_metadata
                )
        elif task_mode == "heavy_tool":
            soft_ratio = 0.55
            hard_ratio = 0.72
            strict_payload_reserve = True
            payload_reserve = 3072 if visualizer_mode else 2048
            if tier_profile.supports_hybrid_thinking_toggle:
                if is_r1_retry:
                    effort = cls.lowest_non_thinking_effort(
                        binding, model, metadata=model_metadata
                    )
                elif explicit_effort and str(explicit_effort).strip().lower() != "auto":
                    effort = str(explicit_effort).strip()
                else:
                    from deeptutor.services.model_selection.reasoning import (
                        supported_reasoning_efforts,
                    )

                    opts = supported_reasoning_efforts(
                        str(binding or ""), str(model or ""), metadata=model_metadata
                    )
                    effort = (
                        "low"
                        if "low" in opts
                        else cls.resolve_auto_reasoning_effort(
                            query,
                            binding=binding,
                            model=model,
                            explicit_effort=explicit_effort,
                            metadata=metadata,
                            model_metadata=model_metadata,
                            has_sources=has_sources,
                        )
                    )
            elif tier_profile.is_reasoning:
                if tier_profile.tier == TIER_LOCAL:
                    floor = 4096
                elif _MEDIUM_MIN_REASONING_RE.search(str(model or "")):
                    # Mandatory-thinking models (Gemini 4 / DeepSeek V4.x) cannot lower
                    # reasoning_effort below medium; expand heavy_tool headroom to 16384
                    # so chain-of-thought never starves JSON/HTML/SVG tool arguments.
                    floor = 16384
                else:
                    floor = 8192
                max_tokens = max(max_tokens, floor)
                if is_r1_retry:
                    effort = cls.lowest_non_thinking_effort(
                        binding, model, metadata=model_metadata
                    )
                    thinking_guard_hint = guard_text
                else:
                    effort = cls.resolve_auto_reasoning_effort(
                        query,
                        binding=binding,
                        model=model,
                        explicit_effort=explicit_effort,
                        metadata=metadata,
                        model_metadata=model_metadata,
                        has_sources=has_sources,
                    )
            else:
                effort = cls.resolve_auto_reasoning_effort(
                    query,
                    binding=binding,
                    model=model,
                    explicit_effort=explicit_effort,
                    metadata=metadata,
                    model_metadata=model_metadata,
                    has_sources=has_sources,
                )
        else:  # "chat"
            soft_ratio = 0.65
            hard_ratio = 0.85
            strict_payload_reserve = False
            payload_reserve = 512
            effort = cls.resolve_auto_reasoning_effort(
                query,
                binding=binding,
                model=model,
                explicit_effort=explicit_effort,
                metadata=metadata,
                model_metadata=model_metadata,
                has_sources=has_sources,
            )

        return ThinkBudgetDecision(
            query_think_class=q_class,
            reasoning_effort=effort,
            max_tokens=max_tokens,
            payload_reserve=payload_reserve,
            soft_ratio=soft_ratio,
            hard_ratio=hard_ratio,
            strict_payload_reserve=strict_payload_reserve,
            thinking_guard_hint=thinking_guard_hint,
            tier_profile=tier_profile,
        )


__all__ = [
    "ModelTier",
    "ModelTierCircuitBreaker",
    "ModelTierProfile",
    "QueryThinkClass",
    "TIER_FRONTIER",
    "TIER_LOCAL",
    "TIER_MID",
    "ThinkBudgetDecision",
    "ThinkBudgetPolicy",
    "get_model_tier_circuit_breaker",
    "load_local_compact_prompts",
    "load_model_hub_capabilities",
    "match_hub_model_entry",
    "resolve_model_tier",
]
