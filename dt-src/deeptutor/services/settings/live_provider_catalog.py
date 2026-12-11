"""Zero-key live provider model catalog synchronized from public model registries.

Keeps onboarding and settings model lists automatically up-to-date as vendors
ship new model generations (without waiting for app releases), while caching
cleanly to disk for instant offline/cold-start reads.

Primary source: ``https://models.dev/api.json`` (authoritative native provider
IDs, release dates, pricing, modalities, reasoning & deprecation metadata).
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from pathlib import Path
from typing import Any

import aiohttp

from deeptutor.runtime.home import get_runtime_data_root
from deeptutor.services.llm.cloud_provider import _get_aiohttp_connector

logger = logging.getLogger(__name__)

MODELS_DEV_URL = "https://models.dev/api.json"
CACHE_TTL_SECONDS = 6 * 3600  # 6 hours

# Map Lucern wizard preset IDs -> ordered candidate keys in models.dev
PROVIDER_SOURCE_KEYS: dict[str, tuple[str, ...]] = {
    "siliconflow": ("siliconflow-cn", "siliconflow"),
    "deepseek": ("deepseek",),
    "zhipu": ("zhipuai",),
    "dashscope": ("alibaba-cn", "alibaba"),
    "moonshot": ("moonshotai-cn", "moonshotai"),
    "volcengine": ("volcengine",),
    "openai": ("openai",),
    "gemini": ("google",),
    "anthropic": ("anthropic",),
    "openrouter": ("openrouter",),
}

_EXCLUDE_ID_RE = re.compile(
    r"(?:embed|embedding|rerank|bge-|whisper|sensevoice|cosyvoice|tts|speech|audio|"
    r"realtime|transcribe|flux|stable-diffusion|dall-e|gpt-image|seedream|seedance|"
    r"sora|veo|imagen|moderation|guard|shield|ocr\b|-healthcare\b|-legal\b|:batch$|"
    r"-search-preview|-deep-research|computer-use|codex-mini|ui-tars|omni-moderation|"
    r"daybreak-red)",
    re.IGNORECASE,
)

_FAST_HINT_RE = re.compile(
    r"(?:^|[-_\s./])(?:flash|flashx|lite|mini|haiku|luna|hydrogen|turbo|air|nano|small|economy|highspeed)(?:$|[-_\s./0-9])",
    re.IGNORECASE,
)
_FLAGSHIP_HINT_RE = re.compile(
    r"(?:astra|opus|fable|carbon|neon|max\b|pro\b)",
    re.IGNORECASE,
)
_VISION_ONLY_HINT_RE = re.compile(r"(?:-vl\b|5v|4v|vision)", re.IGNORECASE)
_REASONING_HINT_RE = re.compile(r"(?:qwq|argon|reasoner|thinking|-r1\b|fable)", re.IGNORECASE)
_DATED_SUFFIX_RE = re.compile(r"-\d{4}-\d{2}-\d{2}$|-\d{6}$|-\d{4}$")

from threading import Lock
from weakref import WeakKeyDictionary

_loop_locks = WeakKeyDictionary()
_lock_guard = Lock()


def _refresh_lock():
    loop = asyncio.get_running_loop()
    with _lock_guard:
        lock = _loop_locks.get(loop)
        if lock is None:
            lock = asyncio.Lock()
            _loop_locks[loop] = lock
        return lock


def _cache_file_path() -> Path:
    return get_runtime_data_root() / "cache" / "live_provider_catalog.json"


def _read_disk_cache() -> dict[str, Any] | None:
    path = _cache_file_path()
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("providers"), dict):
            return data
    except (OSError, ValueError):
        pass
    return None


def _write_disk_cache(payload: dict[str, Any]) -> None:
    path = _cache_file_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError as exc:
        logger.debug("Could not write live provider catalog cache: %s", exc)


def _is_chat_candidate(provider_id: str, model_id: str, meta: dict[str, Any]) -> bool:
    status = str(meta.get("status") or "").strip().lower()
    if status in {"deprecated", "legacy", "retired"}:
        return False
    if _EXCLUDE_ID_RE.search(model_id):
        return False
    mods = meta.get("modalities")
    if isinstance(mods, dict):
        out_mods = mods.get("output")
        if isinstance(out_mods, list) and out_mods and "text" not in out_mods:
            return False
    # Skip noisy Pro/ duplicate mirrors on SiliconFlow when non-Pro exists
    if provider_id == "siliconflow" and model_id.startswith("Pro/"):
        return False
    # Skip third-party hosted models inside DashScope so Qwen stays cleanly native
    if provider_id == "dashscope":
        low = model_id.lower()
        if not (low.startswith("qwen") or low.startswith("qwq")):
            return False
    return True


def _normalize_entry(model_id: str, meta: dict[str, Any]) -> dict[str, Any]:
    cost = meta.get("cost") if isinstance(meta.get("cost"), dict) else {}
    in_cost = float(cost.get("input") or 0.0)
    out_cost = float(cost.get("output") or 0.0)
    mods = meta.get("modalities") if isinstance(meta.get("modalities"), dict) else {}
    in_mods = mods.get("input") if isinstance(mods.get("input"), list) else []
    name = str(meta.get("name") or model_id).strip()
    if "/" in name and len(name) > 28:
        name = name.split("/", 1)[-1]
    return {
        "id": model_id,
        "name": name,
        "release_date": str(meta.get("release_date") or ""),
        "reasoning": bool(meta.get("reasoning")),
        "vision": "image" in in_mods,
        "in_cost": in_cost,
        "out_cost": out_cost,
    }


def _family_stem(model_id: str) -> str:
    """Collapse version numbers & date snapshots to a tier family key so older
    iterations (e.g. claude-fable-5-1, qwen3.8-max, doubao-seed-2-1-pro-260628)
    never crowd out distinct current-gen tiers.
    """
    s = model_id.lower().strip()
    s = re.sub(r"[-_](?:20\d{2}[-_]?\d{2}[-_]?\d{2}|\d{6}|\d{4})$", "", s)
    s = re.sub(r"(?:^|(?<=[-_/a-z]))v?\d+(?:[.-]\d+)*", "", s)
    s = re.sub(r"[-_]+", "-", s).strip("-_/")
    return s or model_id.lower()


def _dedupe_base_families(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Prefer clean rolling aliases over dated snapshots, keeping only the
    newest release for each versioned tier family (e.g. claude-fable-5-2 over 5-1).
    """
    # Entries arrive sorted newest-first; keep newest per exact alias stem first
    ids = {e["id"] for e in entries}
    no_redundant_dates: list[dict[str, Any]] = []
    for e in entries:
        mid = e["id"]
        stripped = _DATED_SUFFIX_RE.sub("", mid)
        if stripped != mid and stripped in ids:
            continue
        no_redundant_dates.append(e)

    seen_stems: set[str] = set()
    out: list[dict[str, Any]] = []
    for e in no_redundant_dates:
        stem = _family_stem(e["id"])
        if stem in seen_stems:
            continue
        seen_stems.add(stem)
        out.append(e)
    return out


def _curate_openrouter(entries: list[dict[str, Any]]) -> dict[str, Any]:
    """Curate top flagship/balanced frontier slugs across major labs on OpenRouter."""
    from deeptutor.services.onboarding.free_tier_catalog import BY_ID

    free_id = BY_ID["openrouter"].recommended_model
    wanted_prefixes = ("google/gemini-", "anthropic/claude-", "openai/gpt-", "deepseek/deepseek-")
    curated: list[dict[str, Any]] = [{"id": free_id, "name": free_id, "role": "free"}]
    used: set[str] = {free_id}

    for pref in wanted_prefixes:
        pool = [
            e
            for e in entries
            if e["id"].startswith(pref) and ":" not in e["id"] and "-pro" not in e["id"].split("/")[-1].lower()
        ]
        if not pool:
            pool = [e for e in entries if e["id"].startswith(pref) and ":" not in e["id"]]
        pool.sort(key=lambda e: (e["release_date"], e["in_cost"]), reverse=True)
        for cand in pool:
            if cand["id"] in used:
                continue
            used.add(cand["id"])
            is_fast = bool(_FAST_HINT_RE.search(cand["id"])) or (0 < cand["in_cost"] <= 0.8)
            role = "fast" if is_fast else "flagship"
            clean_name = cand["name"].split(":", 1)[-1].strip() if ":" in cand["name"] else cand["name"]
            curated.append(
                {
                    "id": cand["id"],
                    "name": clean_name,
                    "role": role,
                    "release_date": cand["release_date"],
                }
            )
            break

    all_ids = [free_id] + [e["id"] for e in entries if e["id"] != free_id][:120]
    return {
        "default_model": free_id,
        "models": curated[:6],
        "all_models": all_ids,
    }


def _curate_provider_models(provider_id: str, raw_models: dict[str, Any]) -> dict[str, Any]:
    raw_entries = [
        _normalize_entry(str(mid).strip(), meta)
        for mid, meta in raw_models.items()
        if isinstance(meta, dict) and _is_chat_candidate(provider_id, str(mid).strip(), meta)
    ]
    # Sort newest first, then higher cost first for stable tie-break
    raw_entries.sort(key=lambda e: (e["release_date"], e["in_cost"], e["out_cost"]), reverse=True)
    all_active_ids = [e["id"] for e in raw_entries[:100]]
    entries = _dedupe_base_families(raw_entries)

    if provider_id == "openrouter":
        return _curate_openrouter(entries)

    if not entries:
        return {"default_model": "", "models": [], "all_models": []}

    # Prefer native models on Volcengine first, while keeping all active models searchable
    if provider_id == "volcengine":
        native = [e for e in entries if e["id"].lower().startswith("doubao")]
        others = [e for e in entries if not e["id"].lower().startswith("doubao")]
        pool_for_curation = native + others[:3]
    else:
        pool_for_curation = entries

    from deeptutor.services.onboarding.free_tier_catalog import BY_ID

    # Focus curation on the freshest distinct tier families (top 6)
    recent_pool = pool_for_curation[:6]
    costs = [e["in_cost"] for e in recent_pool if e["in_cost"] > 0]
    max_cost = max(costs) if costs else 0.0
    min_cost = min(costs) if costs else 0.0

    # 1. Pick Flagship: highest cost among the freshest distinct tier families
    flagship = max(
        recent_pool,
        key=lambda e: (
            e["in_cost"] + e["out_cost"] * 0.25,
            1 if _FLAGSHIP_HINT_RE.search(e["id"]) else 0,
            e["release_date"],
        ),
    )

    # 2. Pick Fast / Free: lowest cost (or explicit fast-tier name) different from flagship
    fast_candidates = [e for e in recent_pool if e["id"] != flagship["id"]]
    fast = None
    if fast_candidates:
        lowest = min(
            fast_candidates,
            key=lambda e: (
                0 if (e["in_cost"] == 0 and e["out_cost"] == 0) else 1,
                0 if _FAST_HINT_RE.search(e["id"]) else 1,
                e["in_cost"],
            ),
        )
        near_fast = [
            e
            for e in fast_candidates
            if (e["in_cost"] == 0 and lowest["in_cost"] == 0)
            or (lowest["in_cost"] > 0 and e["in_cost"] <= lowest["in_cost"] * 1.25)
            or _FAST_HINT_RE.search(e["id"])
        ]
        if near_fast:
            near_fast.sort(
                key=lambda e: (
                    e["release_date"],
                    1 if (e["in_cost"] == 0 and e["out_cost"] == 0) else 0,
                    -e["in_cost"],
                ),
                reverse=True,
            )
            fast = near_fast[0]
        else:
            fast = lowest

    # 3. Pick Recommended (everyday workhorse):
    #    - For cost-first domestic providers (DeepSeek / SiliconFlow / Zhipu), prefer the newest fast/free tier;
    #    - For multi-tier families (OpenAI / Anthropic / Google / DashScope / Moonshot / Volcengine),
    #      prefer the newest balanced mid-tier model (e.g. GPT-6.2 Sol, Claude Sonnet 5.5, Gemini 4 Carbon, Kimi K3.1 Pro).
    mid_candidates = [
        e
        for e in recent_pool
        if e["id"] != flagship["id"]
        and (fast is None or e["id"] != fast["id"])
        and e["in_cost"] > 0
        and e["in_cost"] < max_cost
    ]
    free_preset = BY_ID.get(provider_id)
    exact_free = next(
        (
            e
            for e in raw_entries
            if free_preset
            and e["id"] == free_preset.recommended_model
            and e["in_cost"] == 0
            and e["out_cost"] == 0
        ),
        None,
    )
    if free_preset and free_preset.tier_kind == "permanent_free_model" and exact_free:
        recommended = exact_free
    elif provider_id in {"deepseek", "siliconflow", "zhipu"} and fast is not None:
        recommended = fast
    elif provider_id == "moonshot" and fast is not None and (not mid_candidates or fast["release_date"] > mid_candidates[0]["release_date"]):
        recommended = fast
    elif mid_candidates:
        mid_candidates.sort(
            key=lambda e: (
                1 if re.search(r"(?:sonnet|sol|plus|evolving|carbon)", e["id"], re.I) else 0,
                e["release_date"],
                -e["in_cost"],
            ),
            reverse=True,
        )
        recommended = mid_candidates[0]
    elif fast is not None and max_cost >= 3.0:
        recommended = fast
    else:
        recommended = flagship

    # 4. Assemble up to 4 clean, distinct, truthfully tagged cards
    curated_items: list[dict[str, Any]] = []
    seen: set[str] = set()

    def _add(entry: dict[str, Any] | None, role: str) -> None:
        if not entry or entry["id"] in seen:
            return
        seen.add(entry["id"])
        curated_items.append(
            {
                "id": entry["id"],
                "name": entry["name"],
                "role": role,
                "release_date": entry["release_date"],
            }
        )

    rec_role = "free" if (recommended["in_cost"] == 0 and recommended["out_cost"] == 0) else "recommended"
    _add(recommended, rec_role)
    _add(flagship, "flagship")

    for e in recent_pool:
        if len(curated_items) >= 4:
            break
        if e["id"] in seen:
            continue
        if _VISION_ONLY_HINT_RE.search(e["id"]):
            _add(e, "vision")
        elif _REASONING_HINT_RE.search(e["id"]):
            _add(e, "reasoning")

    if fast and fast["id"] not in seen and len(curated_items) < 4:
        fast_role = "free" if (fast["in_cost"] == 0 and fast["out_cost"] == 0) else "fast"
        _add(fast, fast_role)

    for e in recent_pool:
        if len(curated_items) >= 4:
            break
        if e["id"] in seen:
            continue
        if e["in_cost"] == 0 and e["out_cost"] == 0:
            role = "free"
        elif max_cost > min_cost and e["in_cost"] >= max_cost * 0.75:
            role = "flagship"
        elif _FAST_HINT_RE.search(e["id"]) or (min_cost > 0 and e["in_cost"] <= min_cost * 1.5):
            role = "fast"
        elif e["reasoning"]:
            role = "reasoning"
        else:
            role = "fast"
        _add(e, role)

    return {
        "default_model": free_preset.recommended_model
        if free_preset and free_preset.tier_kind == "permanent_free_model"
        else curated_items[0]["id"]
        if curated_items
        else "",
        "models": curated_items,
        "all_models": all_active_ids,
    }


def _build_catalog_from_models_dev(raw: dict[str, Any]) -> dict[str, Any]:
    providers_out: dict[str, Any] = {}
    for lucern_id, source_keys in PROVIDER_SOURCE_KEYS.items():
        merged_models: dict[str, Any] = {}
        for sk in source_keys:
            prov_obj = raw.get(sk)
            if isinstance(prov_obj, dict) and isinstance(prov_obj.get("models"), dict):
                merged_models = prov_obj["models"]
                if merged_models:
                    break
        if merged_models:
            providers_out[lucern_id] = _curate_provider_models(lucern_id, merged_models)
    return {
        "providers": providers_out,
        "updated_at": int(time.time()),
        "source": "models.dev",
    }


async def _fetch_models_dev_json() -> dict[str, Any] | None:
    from deeptutor.services.model_network import model_route

    timeout = aiohttp.ClientTimeout(total=12)
    connector = _get_aiohttp_connector()
    try:
        route = model_route(MODELS_DEV_URL, None)
        async with aiohttp.ClientSession(
            timeout=timeout,
            connector=connector,
            trust_env=route["mode"] == "inherit",
        ) as session:
            async with session.get(
                MODELS_DEV_URL,
                headers={"User-Agent": "Lucern/1.0"},
                proxy=route.get("proxy_url"),
            ) as resp:
                if resp.status != 200:
                    return None
                data = await resp.json(content_type=None)
                return data if isinstance(data, dict) else None
    except Exception as exc:  # noqa: BLE001
        logger.debug("Live provider catalog fetch from models.dev failed: %s", exc)
        return None


async def get_live_provider_catalog(*, force_refresh: bool = False) -> dict[str, Any]:
    """Return latest zero-key provider model catalogs (with 6h disk cache)."""
    cached = _read_disk_cache()
    now = time.time()
    if (
        not force_refresh
        and cached
        and (now - float(cached.get("updated_at") or 0)) < CACHE_TTL_SECONDS
    ):
        return {**cached, "cached": True}

    async with _refresh_lock():
        if not force_refresh:
            cached2 = _read_disk_cache()
            if cached2 and (time.time() - float(cached2.get("updated_at") or 0)) < CACHE_TTL_SECONDS:
                return {**cached2, "cached": True}

        raw = await _fetch_models_dev_json()
        if raw:
            from deeptutor.services.llm.tariff_cache import write_reference_prices

            try:
                await asyncio.to_thread(write_reference_prices, raw, PROVIDER_SOURCE_KEYS)
            except OSError:
                logger.warning("Could not save public model reference prices")
            catalog = _build_catalog_from_models_dev(raw)
            if catalog.get("providers"):
                _write_disk_cache(catalog)
                return {**catalog, "cached": False}

    if cached:
        return {**cached, "cached": True, "stale": True}
    return {
        "providers": {},
        "updated_at": 0,
        "source": "builtin",
        "cached": False,
    }
