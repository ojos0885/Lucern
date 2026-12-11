"""Optional cloud/HTTP cross-encoder reranking and WP12 abstention support."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from dataclasses import dataclass
from ipaddress import ip_address
import logging
import math
import os
import re
from threading import Lock, RLock
import time
from typing import Any, Callable
import unicodedata
from urllib.parse import urlparse

from deeptutor.services.rag.chunk_types import MetadataMode, NodeWithScore
from deeptutor.services.rag.memory_governor import GovernedCache

logger = logging.getLogger(__name__)

_RERANKER_CACHE_LOCK = RLock()
_RERANKER_CACHE = GovernedCache(capacity=1, ttl=900, global_model=True, lock=_RERANKER_CACHE_LOCK)
_RERANKER_CACHE_MAXSIZE = 1
_WARNED_NO_LOCAL_RERANKER = False

_PINNED_CLIENTS_LOCK = Lock()
_PINNED_CLIENTS: dict[tuple[bool, str, str], Any] = {}
_PINNED_CLIENTS_MAXSIZE = 16

_LOOPBACK_RERANK_BREAKER_LOCK = RLock()
_LOOPBACK_RERANK_BREAKER_TTL_SECONDS = 30.0
_LOOPBACK_RERANK_BREAKER: dict[tuple[str, str], dict[str, Any]] = {}


def _is_loopback_rerank_url(url: str | None) -> bool:
    if not url:
        return False
    try:
        host = (urlparse(str(url)).hostname or "").strip().lower().rstrip(".")
    except ValueError:
        return False
    if not host:
        return False
    if host == "localhost":
        return True
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return False


def _rerank_endpoint_key(url: str | None) -> tuple[str, str] | None:
    if not url:
        return None
    try:
        parsed = urlparse(str(url))
    except ValueError:
        return None
    if not parsed.scheme or not parsed.netloc:
        return None
    return (parsed.scheme.lower(), parsed.netloc.lower())


def _is_rerank_breaker_open_readonly(key: tuple[str, str] | None) -> bool:
    if key is None:
        return False
    with _LOOPBACK_RERANK_BREAKER_LOCK:
        entry = _LOOPBACK_RERANK_BREAKER.get(key)
        return entry is not None and time.monotonic() < entry["open_until"]


def _acquire_rerank_breaker_slot(key: tuple[str, str] | None) -> tuple[bool, bool]:
    if key is None:
        return False, False
    with _LOOPBACK_RERANK_BREAKER_LOCK:
        entry = _LOOPBACK_RERANK_BREAKER.get(key)
        if entry is None:
            return False, False
        now = time.monotonic()
        if now < entry["open_until"]:
            return True, False
        if not entry.get("probe_in_flight", False):
            entry["probe_in_flight"] = True
            return False, True
        return True, False


def _trip_rerank_breaker(key: tuple[str, str] | None) -> None:
    if key is None:
        return
    with _LOOPBACK_RERANK_BREAKER_LOCK:
        _LOOPBACK_RERANK_BREAKER[key] = {
            "open_until": time.monotonic() + _LOOPBACK_RERANK_BREAKER_TTL_SECONDS,
            "probe_in_flight": False,
        }


def _reset_rerank_breaker(key: tuple[str, str] | None) -> None:
    if key is None:
        return
    with _LOOPBACK_RERANK_BREAKER_LOCK:
        _LOOPBACK_RERANK_BREAKER.pop(key, None)


def _release_rerank_half_open_probe(key: tuple[str, str] | None) -> None:
    if key is None:
        return
    with _LOOPBACK_RERANK_BREAKER_LOCK:
        entry = _LOOPBACK_RERANK_BREAKER.get(key)
        if entry is not None:
            entry["probe_in_flight"] = False


def _clear_pinned_clients() -> None:
    with _PINNED_CLIENTS_LOCK:
        clients = list(_PINNED_CLIENTS.values())
        _PINNED_CLIENTS.clear()
    for client in clients:
        try:
            client.close()
        except Exception:
            pass


_CLOUD_RERANK_HEALTH_LOCK = Lock()
_CLOUD_RERANK_HEALTH: dict[str, Any] = {
    "consecutive_failures": 0,
    "last_error": "",
    "wire_format": "",
}


def _record_cloud_rerank_health(*, ok: bool, wire_format: str = "", error: str = "") -> None:
    with _CLOUD_RERANK_HEALTH_LOCK:
        if ok:
            _CLOUD_RERANK_HEALTH["consecutive_failures"] = 0
            _CLOUD_RERANK_HEALTH["last_error"] = ""
            if wire_format:
                _CLOUD_RERANK_HEALTH["wire_format"] = wire_format
        else:
            _CLOUD_RERANK_HEALTH["consecutive_failures"] = (
                int(_CLOUD_RERANK_HEALTH.get("consecutive_failures") or 0) + 1
            )
            _CLOUD_RERANK_HEALTH["last_error"] = str(error or "error")[:160]
            if wire_format:
                _CLOUD_RERANK_HEALTH["wire_format"] = wire_format


def get_cloud_rerank_health() -> dict[str, Any]:
    """Return process-local sanitized cloud rerank failure status (never exposes secrets)."""
    with _CLOUD_RERANK_HEALTH_LOCK:
        return dict(_CLOUD_RERANK_HEALTH)


def clear_reranker_cache() -> None:
    """Drop cached reranker models (used by tests and settings changes)."""
    global _WARNED_NO_LOCAL_RERANKER
    with _RERANKER_CACHE_LOCK:
        _RERANKER_CACHE.clear()
        _WARNED_NO_LOCAL_RERANKER = False
    _clear_window_capability()
    _clear_pinned_clients()
    with _LOOPBACK_RERANK_BREAKER_LOCK:
        _LOOPBACK_RERANK_BREAKER.clear()
    _record_cloud_rerank_health(ok=True)


def _cross_encoder(
    model_name: str,
    loader: Callable[[str], Any] | None = None,
) -> Any | None:
    global _WARNED_NO_LOCAL_RERANKER
    with _RERANKER_CACHE_LOCK:
        cached = _RERANKER_CACHE.get(model_name)
        if cached is not None:
            _RERANKER_CACHE.move_to_end(model_name)
            return cached

        if loader is None:
            if not _WARNED_NO_LOCAL_RERANKER:
                _WARNED_NO_LOCAL_RERANKER = True
                logger.warning(
                    "Reranker model %r is configured without an active HTTP rerank endpoint; "
                    "in-process cross-encoder is removed, returning first-stage retrieval unchanged.",
                    model_name,
                )
            return None

        try:
            model = loader(model_name)
        except ImportError as exc:
            logger.warning(
                "Reranker model %r is configured, but optional loader dependency is unavailable (%s); "
                "using embedding retrieval unchanged.",
                model_name,
                exc,
            )
            return None
        except Exception as exc:
            logger.warning(
                "Failed to load reranker model %r; using embedding retrieval unchanged: %s",
                model_name,
                exc,
            )
            return None

        _RERANKER_CACHE[model_name] = model
        _RERANKER_CACHE.move_to_end(model_name)
        while len(_RERANKER_CACHE) > _RERANKER_CACHE_MAXSIZE:
            _RERANKER_CACHE.popitem(last=False)

    return model


@dataclass
class _CrossEncoderHit(NodeWithScore):
    """A score actually produced by a cross-encoder; preserves raw unclipped logit for calibration."""

    raw_logit: float | None = None


def _sigmoid(value: float) -> float:
    """Convert cross-encoder logits to a stable 0..1 source score."""
    try:
        if value >= 0:
            return 1.0 / (1.0 + math.exp(-value))
        exp_value = math.exp(value)
        return exp_value / (1.0 + exp_value)
    except (OverflowError, ValueError):
        return 1.0 if value > 0 else 0.0


def _identity_logits(scores: Any) -> Any:
    return scores


def _fallback_rerank_nodes(
    query: str,
    nodes: list[Any],
    *,
    top_k: int,
    model_name: str,
    loader: Callable[[str], Any] | None = None,
) -> list[Any]:
    """Run an injected custom ``loader`` if provided; otherwise return first-stage hits."""
    requested = max(1, int(top_k))
    if not query or not nodes or not model_name:
        return nodes[:requested]

    model = _cross_encoder(model_name, loader)
    if model is None:
        return nodes[:requested]

    candidate_nodes = nodes[:12] if loader is None else nodes
    pairs = [
        (query, result.node.get_content(metadata_mode=MetadataMode.LLM))
        for result in candidate_nodes
    ]
    try:
        predict_options: dict[str, Any] = {"activation_fct": _identity_logits}
        if loader is None:
            predict_options["batch_size"] = max(1, int(os.getenv("DEEPTUTOR_RERANK_BATCH", "32")))
            soft_timeout = float(os.getenv("DEEPTUTOR_RERANK_CPU_TIMEOUT_S", "2.5") or 2.5)
            pool = ThreadPoolExecutor(max_workers=1)
            try:
                future = pool.submit(model.predict, pairs, **predict_options)
                raw_scores = future.result(timeout=soft_timeout)
            finally:
                pool.shutdown(wait=False, cancel_futures=True)
        else:
            raw_scores = model.predict(pairs, **predict_options)
        ranked = sorted(
            (
                (index, float(score))
                for index, score in enumerate(raw_scores)
                if math.isfinite(float(score))
            ),
            key=lambda item: item[1],
            reverse=True,
        )[:requested]
    except FuturesTimeoutError:
        logger.warning(
            "Reranker model %r timed out after scoring %d candidates; "
            "using embedding retrieval unchanged",
            model_name,
            len(candidate_nodes),
        )
        return nodes[:requested]
    except Exception as exc:
        logger.warning(
            "Reranker model %r failed while scoring %d candidates; "
            "using embedding retrieval unchanged: %s",
            model_name,
            len(candidate_nodes),
            exc,
        )
        return nodes[:requested]

    return [
        _CrossEncoderHit(
            node=candidate_nodes[index].node,
            score=_sigmoid(score),
            raw_logit=float(score),
        )
        for index, score in ranked
    ]


_ORIGINAL_RERANK_NODES = _fallback_rerank_nodes
_RERANK_REMOTE_DEFAULT = "http://127.0.0.1:8123/v1/rerank"


def remote_rerank_enabled() -> bool:
    return os.getenv("DEEPTUTOR_RERANK_REMOTE", "1").strip() != "0"


def remote_rerank_url() -> str:
    return os.getenv("DEEPTUTOR_RERANK_URL", "").strip() or _RERANK_REMOTE_DEFAULT


class LocalRerankProtocolError(RuntimeError):
    """A negotiated local window request must not silently downgrade."""


_WINDOW_POLICY = "bge-sliding-max-v1"
_WINDOW_CAPABILITY_TTL = 60.0
_WINDOW_CAPABILITY_LOCK = Lock()
_WINDOW_CAPABILITY = None
_POLICY_UNSET = object()


def _clear_window_capability():
    global _WINDOW_CAPABILITY
    with _WINDOW_CAPABILITY_LOCK:
        _WINDOW_CAPABILITY = None


def _local_model_path_sha(value):
    """Bind a local model directory without exposing its absolute path in health."""
    import hashlib
    from pathlib import Path, PureWindowsPath

    if not isinstance(value, str) or not value:
        return None
    if os.name == "nt":
        path = PureWindowsPath(value)
        if (
            not path.is_absolute()
            or len(path.drive) != 2
            or not path.drive[0].isalpha()
            or path.drive[1] != ":"
        ):
            return None
    elif not Path(value).is_absolute():
        return None
    try:
        canonical = os.path.normcase(str(Path(value).resolve(strict=False)))
    except (OSError, ValueError):
        return None
    if os.name == "nt":
        resolved = PureWindowsPath(canonical)
        if (
            not resolved.is_absolute()
            or len(resolved.drive) != 2
            or not resolved.drive[0].isalpha()
            or resolved.drive[1] != ":"
        ):
            return None
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


_LOCAL_WINDOW_RERANKERS: frozenset[str] = frozenset({
    "bge-reranker-base",
    "baai/bge-reranker-base",
    "bge-reranker-v2-m3",
    "baai/bge-reranker-v2-m3",
    "qwen3-reranker-0.6b",
    "qwen/qwen3-reranker-0.6b",
})


def _window_health_url(url, model_name):
    from ipaddress import ip_address
    from urllib.parse import urlsplit, urlunsplit

    if (
        model_name.strip().lower() not in _LOCAL_WINDOW_RERANKERS
        and _local_model_path_sha(model_name) is None
    ):
        return None
    try:
        parts = urlsplit(url)
        if (
            parts.scheme not in {"http", "https"}
            or parts.path != "/v1/rerank"
            or parts.query
            or parts.fragment
            or parts.username
            or parts.password
            or not ip_address(parts.hostname or "").is_loopback
        ):
            return None
        _ = parts.port
        return urlunsplit((parts.scheme, parts.netloc, "/health", "", ""))
    except ValueError:
        return None


def _local_open(request, timeout):
    return _pinned_open(request, timeout, configured=True)


def _advertised_windowing(body):
    value = body.get("rerank_windowing") if isinstance(body, dict) else None
    if value is None:
        return False
    if not isinstance(value, dict):
        raise LocalRerankProtocolError("Local reranker returned an invalid window capability")
    if value.get("supported") is False:
        return False
    if (
        value.get("supported") is not True
        or value.get("policy") != _WINDOW_POLICY
        or str(body.get("rerank_model") or "").strip().lower() not in _LOCAL_WINDOW_RERANKERS
        or type(value.get("max_length")) is not int
        or value["max_length"] != 512
        or type(value.get("stride")) is not int
        or value["stride"] != 64
        or type(value.get("max_windows_per_document")) is not int
        or value["max_windows_per_document"] != 8
    ):
        raise LocalRerankProtocolError("Local reranker window capability is incompatible")
    return True


def _local_rerank_policy(url, model_name):
    """Cache only capability metadata, for one exact configuration for five seconds."""
    import json, urllib.error, urllib.request

    global _WINDOW_CAPABILITY
    key, health_url, is_loopback = (url, model_name), _window_health_url(url, model_name), _is_loopback_rerank_url(url)
    endpoint_key = _rerank_endpoint_key(url) if is_loopback else None
    with _WINDOW_CAPABILITY_LOCK:
        previous = _WINDOW_CAPABILITY
        if previous is not None and previous[0] != key:
            _WINDOW_CAPABILITY = previous = None
        if health_url is None:
            _WINDOW_CAPABILITY = None
            return None
        if previous is not None and time.monotonic() < previous[1]:
            return previous[2]
    if is_loopback and not (previous is not None and previous[2]) and _is_rerank_breaker_open_readonly(endpoint_key):
        return None
    try:
        with _local_open(urllib.request.Request(health_url, method="GET"), timeout=1.0 if is_loopback else 5.0) as resp:
            raw = resp.read(65537)
        if len(raw) > 65536:
            raise LocalRerankProtocolError("Local reranker capability response is too large")
        body = json.loads(raw)
        expected_sha = _local_model_path_sha(model_name)
        if expected_sha is not None and isinstance(body, dict) and body.get("rerank_model_path_sha256") is not None and body["rerank_model_path_sha256"] != expected_sha:
            raise LocalRerankProtocolError("Configured local reranker path does not match the service identity")
        if expected_sha is None or (isinstance(body, dict) and body.get("rerank_model_path_sha256") == expected_sha):
            windows = _advertised_windowing(body)
            caps = body.get("capabilities") if isinstance(body, dict) else None
            local = caps.get("local_retrieval") if isinstance(caps, dict) else None
            controlled = windows or (
                isinstance(body, dict) and isinstance(local, dict)
                and str(body.get("rerank_model") or "").strip().lower() in _LOCAL_WINDOW_RERANKERS
                and local.get("protocol") == "deeptutor-local-retrieval" and local.get("version") == 1
                and bool(local.get("query_instruction_id"))
            )
            enabled = {"window_supported": windows} if controlled else None
        else:
            enabled = None
    except urllib.error.HTTPError as error:
        code = error.code
        error.close()
        if code not in {404, 405, 501} or (previous is not None and previous[2]):
            raise LocalRerankProtocolError("Local reranker capability check failed; retry when the service is ready") from None
        enabled = None
    except (OSError, urllib.error.URLError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        if previous is not None and previous[2]:
            raise LocalRerankProtocolError("Previously negotiated local reranker is unavailable; no downgrade was attempted") from None
        if is_loopback and isinstance(exc, (OSError, urllib.error.URLError)):
            _trip_rerank_breaker(endpoint_key)
        return None
    with _WINDOW_CAPABILITY_LOCK:
        if _WINDOW_CAPABILITY is None or _WINDOW_CAPABILITY[0] == key:
            _WINDOW_CAPABILITY = (key, time.monotonic() + _WINDOW_CAPABILITY_TTL, enabled)
    return enabled


def _window_request_enabled(url, model_name, policy, windowing=None):
    if windowing is not None and type(windowing) is not bool:
        raise ValueError("windowing must be a boolean or None")
    requested = os.getenv("DEEPTUTOR_RERANK_WINDOWING", "0").strip() == "1" if windowing is None else windowing
    if not requested or _window_health_url(url, model_name) is None:
        return False
    if policy is None or not policy["window_supported"]:
        raise LocalRerankProtocolError("Windowed reranking was explicitly requested but this local service does not advertise the reviewed policy")
    return True


def _validate_window_coverage(body, count):
    value = body.get("windowing") if isinstance(body, dict) else None
    if not isinstance(value, dict) or value.get("applied") is not True or value.get("policy") != _WINDOW_POLICY:
        raise LocalRerankProtocolError("Local reranker did not acknowledge the negotiated window policy")
    integers = ("document_count", "window_count", "documents_windowed", "documents_fully_covered",
                "capped_documents", "max_windows_per_document", "stride", "input_limit", "max_pair_tokens_observed")
    if (
        body.get("model") != "bge-reranker-base" or any(type(value.get(k)) is not int for k in integers)
        or value["document_count"] != count or value["documents_fully_covered"] != count or value["capped_documents"] != 0
        or not count <= value["window_count"] <= count * 8 or not 0 <= value["documents_windowed"] <= count
        or not count + value["documents_windowed"] <= value["window_count"] <= count + 7 * value["documents_windowed"]
        or value["stride"] != 64 or value["max_windows_per_document"] != 8 or value["input_limit"] != 512
        or not 0 < value["max_pair_tokens_observed"] <= 512
    ):
        raise LocalRerankProtocolError("Local reranker did not confirm complete document coverage within the reviewed limits")


def _detect_rerank_wire_format(url: str) -> str:
    from urllib.parse import urlsplit

    parts = urlsplit(url)
    host, path = (parts.hostname or "").lower(), (parts.path or "").lower()
    if "dashscope" in host or "/services/rerank/text-rerank" in path:
        return "dashscope"
    return "voyage" if "voyageai.com" in host else "standard"


def _build_remote_rerank_payload(url: str, query: str, documents: list[str], model_name: str, *, windowing: bool, cloud_mode: bool) -> dict[str, Any]:
    wire = _detect_rerank_wire_format(url)
    if wire == "dashscope":
        return {"model": model_name, "input": {"query": query, "documents": documents}, "parameters": {"return_documents": False}}
    if wire == "voyage":
        return {"model": model_name, "query": query, "documents": documents, "return_documents": False}
    data: dict[str, Any] = {"query": query, "documents": documents, "model": model_name}
    if windowing:
        data["windowing"] = True
    elif cloud_mode:
        data["return_documents"] = False
    return data


def _validate_rerank_endpoint_url(url: str, *, resolve_dns: bool = True) -> str:
    from deeptutor.utils.pinned_http import DestinationRejected, resolve_addresses, validate_destination

    try:
        (resolve_addresses if resolve_dns else validate_destination)(url, private_origin=url)
    except DestinationRejected as exc:
        raise ValueError("reranker_api_url cannot target an unverified or restricted address.") from exc
    return str(url).strip()


def _pinned_open(request, timeout, *, configured):
    import io, urllib.error, httpx
    from deeptutor.services.network_gateway import application_http_options
    from deeptutor.utils.pinned_http import DestinationRejected, PinnedTransport

    url, route = request.full_url, application_http_options
    limit = 65537 if request.get_method() == "GET" else 8 * 1024 * 1024
    parsed = urlparse(url)
    client_key = (bool(configured), parsed.scheme, parsed.netloc)
    if _is_loopback_rerank_url(url) and isinstance(timeout, (int, float)) and not isinstance(timeout, bool):
        tv = float(timeout)
        timeout = httpx.Timeout(connect=min(tv, 0.12), read=tv, write=min(tv, 10.0), pool=min(tv, 5.0))

    def _consume(client) -> io.BytesIO:
        with client.stream(request.get_method(), url, headers=dict(request.header_items()), content=request.data, follow_redirects=False, timeout=timeout) as resp:
            if not resp.is_success:
                raise urllib.error.HTTPError(url, resp.status_code, resp.reason_phrase, resp.headers, None)
            body = bytearray()
            for chunk in resp.iter_bytes(chunk_size=65536):
                if len(body) + len(chunk) > limit:
                    raise ValueError("Reranker response is too large.")
                body.extend(chunk)
            return io.BytesIO(body)

    try:
        is_http = parsed.scheme.lower() == "http"
        is_real_pinned = getattr(PinnedTransport, "__module__", "") == "deeptutor.utils.pinned_http"
        can_pool = getattr(httpx.Client, "__module__", "").startswith("httpx") and is_real_pinned
        tkw: dict[str, Any] = {"private_origin": url if configured else None, "route": route}
        if is_http and is_real_pinned:
            tkw["factory"] = lambda **kw: httpx.HTTPTransport(verify=False, **kw)
        if can_pool:
            with _PINNED_CLIENTS_LOCK:
                pooled = _PINNED_CLIENTS.get(client_key)
                if pooled is None or getattr(pooled, "is_closed", False):
                    if len(_PINNED_CLIENTS) >= _PINNED_CLIENTS_MAXSIZE:
                        try:
                            _PINNED_CLIENTS.pop(next(iter(_PINNED_CLIENTS))).close()
                        except Exception:
                            pass
                    pooled = httpx.Client(transport=PinnedTransport(**tkw), trust_env=False, timeout=timeout, verify=not is_http)
                    _PINNED_CLIENTS[client_key] = pooled
            return _consume(pooled)
        with httpx.Client(transport=PinnedTransport(**tkw), trust_env=False, timeout=timeout, verify=not is_http) as client:
            return _consume(client)
    except DestinationRejected as exc:
        raise ValueError("The reranker address could not be verified.") from exc
    except httpx.TimeoutException as exc:
        raise TimeoutError("The reranker timed out.") from exc
    except httpx.HTTPError as exc:
        raise urllib.error.URLError("Could not connect to the reranker.") from exc


def _configured_open(request, timeout): return _pinned_open(request, timeout, configured=True)
def _cloud_open(request, timeout): return _pinned_open(request, timeout, configured=False)


def _remote_rerank_logits(url: str, query: str, documents: list[str], model_name: str, *, _local_policy=_POLICY_UNSET, windowing: bool | None = None, api_key: str = "", cloud_mode: bool = False, timeout_override: float | None = None) -> list[float]:
    import json, urllib.request
    from types import SimpleNamespace
    from deeptutor.services.media_budget import media_attempt

    url = _validate_rerank_endpoint_url(url, resolve_dns=False)
    policy = None if cloud_mode else (_local_rerank_policy(url, model_name) if _local_policy is _POLICY_UNSET else _local_policy)
    windowing_flag = False if cloud_mode else _window_request_enabled(url, model_name, policy, windowing)
    data = _build_remote_rerank_payload(url, query, documents, model_name, windowing=windowing_flag, cloud_mode=cloud_mode)
    headers = {"Content-Type": "application/json"}
    if token := (api_key or "").strip():
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, data=json.dumps(data).encode("utf-8"), headers=headers, method="POST")
    try:
        timeout = float(timeout_override) if timeout_override is not None else float(os.getenv("DEEPTUTOR_CLOUD_RERANK_TIMEOUT" if cloud_mode else "DEEPTUTOR_RERANK_TIMEOUT", "15" if cloud_mode else "60"))
        opener = _local_open if policy is not None else (_cloud_open if cloud_mode else _configured_open)
        cfg = SimpleNamespace(binding="custom" if cloud_mode else "vllm", model=model_name, base_url=url, api_key=api_key)
        with media_attempt("rerank", cfg, len(documents), "documents"), opener(request, timeout=timeout) as response:
            body = json.loads(response.read().decode("utf-8"))
        if windowing_flag:
            _validate_window_coverage(body, len(documents))
        return _indexed_logits(body, len(documents), allow_partial=cloud_mode)
    except LocalRerankProtocolError:
        raise
    except Exception:
        if policy is not None:
            raise LocalRerankProtocolError("Negotiated local reranking failed; no policy downgrade or in-process fallback was attempted. Check service readiness and use shorter queries/chunks if its input limits were exceeded.") from None
        raise


def _probe_err(
    error_code: str,
    message: str,
    *,
    latency_ms: int = 0,
    wire_format: str = "",
    status_code: int | None = None,
) -> dict[str, Any]:
    return {
        "ok": False,
        "latency_ms": latency_ms,
        "wire_format": wire_format,
        "status_code": status_code,
        "error_code": error_code,
        "message": message,
    }


def probe_cloud_rerank(
    url: str, model_name: str, *, api_key: str = "", timeout: float = 5.0
) -> dict[str, Any]:
    """Run a minimal 2-document probe against a configured rerank endpoint."""
    import socket, urllib.error

    clean_model = str(model_name or "").strip()
    if not clean_model:
        return _probe_err("missing_model", "Reranker model name is required.")
    try:
        clean_url = _validate_rerank_endpoint_url(url, resolve_dns=False)
    except ValueError as exc:
        return _probe_err("invalid_url", str(exc))

    wire = _detect_rerank_wire_format(clean_url)
    bounded_timeout = max(1.0, min(float(timeout), 10.0))
    started = time.perf_counter()
    try:
        scores = _remote_rerank_logits(
            clean_url,
            "calculus derivative rule",
            ["The derivative of x^2 with respect to x is 2x.", "Bananas are a tropical fruit grown in warm climates."],
            clean_model,
            api_key=api_key,
            cloud_mode=True,
            timeout_override=bounded_timeout,
        )
        elapsed_ms = max(1, int((time.perf_counter() - started) * 1000))
        if not scores or len(scores) != 2:
            return _probe_err("bad_response", "Endpoint responded but did not return valid rerank scores.", latency_ms=elapsed_ms, wire_format=wire, status_code=200)
        _record_cloud_rerank_health(ok=True, wire_format=wire)
        return {"ok": True, "latency_ms": elapsed_ms, "wire_format": wire, "status_code": 200, "error_code": "", "message": ""}
    except urllib.error.HTTPError as exc:
        elapsed_ms = max(1, int((time.perf_counter() - started) * 1000))
        code = int(exc.code)
        if code in {301, 302, 303, 307, 308}:
            err_code, msg = "redirect_blocked", f"Endpoint returned HTTP {code} redirect; redirects are blocked for security."
        elif code in {401, 403}:
            err_code, msg = "auth_error", f"Authentication failed (HTTP {code}). Check the rerank API key."
        elif code == 404:
            err_code, msg = "not_found", "Endpoint or reranker model was not found (HTTP 404)."
        elif code == 429:
            err_code, msg = "rate_limited", "Rerank endpoint rate limit reached (HTTP 429)."
        else:
            err_code, msg = "http_error", f"Rerank endpoint rejected the request (HTTP {code})."
        return _probe_err(err_code, msg, latency_ms=elapsed_ms, wire_format=wire, status_code=code)
    except (TimeoutError, socket.timeout):
        elapsed_ms = max(1, int((time.perf_counter() - started) * 1000))
        return _probe_err("timeout", f"Connection timed out after {bounded_timeout:.1f}s.", latency_ms=elapsed_ms, wire_format=wire)
    except urllib.error.URLError as exc:
        elapsed_ms = max(1, int((time.perf_counter() - started) * 1000))
        if isinstance(getattr(exc, "reason", None), (TimeoutError, socket.timeout)):
            return _probe_err("timeout", f"Connection timed out after {bounded_timeout:.1f}s.", latency_ms=elapsed_ms, wire_format=wire)
        return _probe_err("unreachable", "Could not reach the rerank endpoint. Check the URL and network access.", latency_ms=elapsed_ms, wire_format=wire)
    except ValueError as exc:
        elapsed_ms = max(1, int((time.perf_counter() - started) * 1000))
        return _probe_err("bad_response", str(exc), latency_ms=elapsed_ms, wire_format=wire)
    except Exception:
        elapsed_ms = max(1, int((time.perf_counter() - started) * 1000))
        return _probe_err("error", "Rerank connection check failed.", latency_ms=elapsed_ms, wire_format=wire)


def _extract_remote_results(body: Any) -> list[Any] | None:
    if not isinstance(body, dict):
        return None
    if isinstance(body.get("results"), list):
        return body["results"]
    output = body.get("output")
    if isinstance(output, dict) and isinstance(output.get("results"), list):
        return output["results"]
    if isinstance(body.get("data"), list):
        return body["data"]
    return None


def _indexed_logits(body, count, *, allow_partial: bool = False):
    results = _extract_remote_results(body)
    if not isinstance(results, list):
        raise ValueError("Remote reranker response missing results list")
    if not allow_partial and len(results) != count:
        raise ValueError("Remote reranker must return one indexed score per document")
    if allow_partial and (len(results) == 0 or len(results) > count):
        raise ValueError("Remote reranker returned an unexpected number of results")
    scores: dict[int, float] = {}
    for item in results:
        index = item.get("index") if isinstance(item, dict) else None
        if type(index) is not int or not 0 <= index < count or index in scores:
            raise ValueError("Remote reranker returned an invalid or duplicate document index")
        if "logit" in item:
            score = float(item["logit"])
        elif "relevance_score" in item:
            probability = float(item["relevance_score"])
            if not math.isfinite(probability) or not 0 <= probability <= 1:
                raise ValueError("Remote reranker relevance score is outside [0, 1]")
            score = math.log(max(probability, 1e-15) / max(1 - probability, 1e-15))
        else:
            raise ValueError("Remote reranker result has no score")
        if not math.isfinite(score):
            raise ValueError("Remote reranker returned a non-finite score")
        scores[index] = score
    return [scores.get(index, float("-inf")) for index in range(count)]


_QUESTION_LINKS = re.compile(r"为什么|为何|如何|怎样|中的|(?:之间)?的关系(?=[？?。!！\s]*$)")

_RERANKER_ABSTENTION_CEILINGS: tuple[tuple[tuple[str, ...], float, float], ...] = (
    (("bge-reranker-base",), 0.25, 0.01),
    (("bge-reranker-v2-m3", "bge-reranker-large", "bge-reranker-v2-gemma"), 0.22, 0.02),
    (
        (
            "jina-reranker",
            "rerank-v3",
            "rerank-english",
            "rerank-multilingual",
            "gte-rerank",
            "qwen3-reranker",
            "bce-reranker",
            "voyage-rerank",
            "rerank-2",
        ),
        0.20,
        0.02,
    ),
)
_CJK_GLUE_PARTICLES = frozenset("的了在地得与和及之")


def _abstention_thresholds_for_model(model_name: str) -> tuple[float, float] | None:
    name = (model_name or "").strip().lower().replace("\\", "/").rstrip("/")
    if not name:
        return None
    for patterns, long_ceiling, short_ceiling in _RERANKER_ABSTENTION_CEILINGS:
        if any(pat in name for pat in patterns):
            return long_ceiling, short_ceiling
    return None


def _is_substantive_cjk_token(term: str) -> bool:
    if term.startswith("c3:"):
        body = term[3:]
        return len(body) == 3 and body[0] not in _CJK_GLUE_PARTICLES and body[-1] not in _CJK_GLUE_PARTICLES
    if term.startswith("c2:"):
        body = term[3:]
        return len(body) == 2 and body[0] not in _CJK_GLUE_PARTICLES and body[-1] not in _CJK_GLUE_PARTICLES
    return True


_EN_ABSTENTION_STOPWORDS = frozenset(
    "a an as at be by do go he if in is it me my no of on or so to up us we the and for are but not you all "
    "any can had her was one our out day get has him his how its may new now old see two way who did let put say "
    "she too use what when where which while with from that this they their there these those then than them into "
    "onto upon over under about after before between during does have been being were will would could should "
    "explain describe define role steps mechanism process effect used using make made such some more most very "
    "also just only each both many much here why whether state clarify summarize distinguish compare contrast "
    "outline analyze examine prove show derive write compute calculate evaluate holds hold satisfy satisfying "
    "follows follow apply applies determine identify verify report quote provide give list cite find check "
    "audit relate relates differ differs exact brief briefly clearly based according".split()
)
_EN_ABSTENTION_STOPWORDS = frozenset(f"word:{w}" for w in _EN_ABSTENTION_STOPWORDS)

_GENERIC_ACADEMIC_EN_WORDS = frozenset(
    f"word:{w}"
    for w in (
        "function functions energy system systems method methods model models result results value values "
        "number numbers theory table figure section chapter paper study point points space state level order "
        "group field power force graph class index range scale error bound ratio proof proofs theorem theorems "
        "lemma lemmas corollary proposition definition definitions remark axiom postulate principle hypothesis "
        "conjecture inequality identity algorithm technique criterion criteria rule law logic basic first second "
        "third total large small general special common normal standard primary complex simple direct linear "
        "global local static dynamic modern history social human world problem example solution question answer "
        "analysis structure property properties condition conditions formula formulas equation equations "
        "variable variables change changes growth factor factors rate rates work"
    ).split()
)


def _fold_ascii(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text or "")
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


def _distinctive_en_words(query: str, terms: set[str]) -> set[str]:
    acronyms = {f"word:{m.lower()}" for m in re.findall(r"\b[a-z]?[A-Z]{2,}[A-Za-z0-9]*\b", query or "")}
    return {
        t
        for t in terms
        if t.startswith("word:")
        and t not in _EN_ABSTENTION_STOPWORDS
        and t not in _GENERIC_ACADEMIC_EN_WORDS
        and (len(t) >= 10 or t in acronyms)
    }


_REAL_MATH_FORMULA_RE = re.compile(
    r"(?:[=^]|\\[a-zA-Z]+|\b[a-zA-Z]\s*\(\s*[a-zA-Z0-9,\s+\-*/]{1,16}\s*\))"
)
_CJK_SOURCE_FRAME_RE = re.compile(
    r"^\s*(?:仅)?(?:依据|根据|按照|基于|结合|在)\s*"
    r"(?:《[^》]{2,80}》|[A-Za-z0-9_.-]{2,40})"
    r"(?:\s*[（(][^）)]{1,90}[）)])?"
    r"\s*[，,：:、\s]*"
    r"(?:请)?(?:引用|说明|解释|回答|给出|列出|查找|总结|报告)?\s*"
    r"(?:其中|该法中|该书中|文中|该文档中)?(?:关于)?\s*",
    re.IGNORECASE,
)
_EN_SOURCE_FRAME_RE = re.compile(
    r"^\s*(?:using\s+(?:only|strictly)|based\s+on|according\s+to|from|in|audit)\s+"
    r'(?:the\s+)?(?P<source_ref>["“][^"”\n]{2,110}["”]|[A-Za-z0-9_./-]+(?:[ \t]+[A-Za-z0-9_./-]+){0,12})(?:[ \t]*\([^)]{2,90}\))?'
    r"\s*[,:]\s*(?:please\s+)?(?:state|give|report|explain|describe|outline|distinguish|analyze|examine|list|cite|find|provide|summarize|compare)?\s*(?:the\s+)?",
    re.IGNORECASE,
)
_QUOTED_TARGET_RE = re.compile(r"[“「『\"]([^”」』\"]{4,120})[”」』\"]")


def _strip_source_framing(query: str) -> tuple[str, bool]:
    raw = (query or "").strip()
    for pat in (_CJK_SOURCE_FRAME_RE, _EN_SOURCE_FRAME_RE):
        m = pat.match(raw)
        if m:
            rest = raw[m.end() :].strip()
            if len(rest) >= 6:
                return rest, True
    return raw, False


_NON_ENTITY_TITLE_WORDS = frozenset(
    "theorem lemma corollary proposition definition remark appendix axiom postulate principle hypothesis conjecture".split()
)
_CLAUSE_SPLIT = re.compile(r"\b(?:and|versus|whereas|with|compared\s+to)\b", re.I)
_PREP_SPLIT = re.compile(r"\b(?:for|about|regarding|concerning|of|in)\b", re.I)


def _clause_words(text: str) -> list[str]:
    folded = _fold_ascii(text).casefold()
    return [
        _en_stem_key(word)
        for word in re.findall(r"[a-z]{3,}", folded)
        if f"word:{word}" not in _EN_ABSTENTION_STOPWORDS
        and f"word:{word}" not in _GENERIC_ACADEMIC_EN_WORDS
    ]


def _covers_clause(clause: set[str], passage: set[str]) -> bool:
    if len(clause) <= 2:
        return clause <= passage
    return len(clause & passage) >= max(2, math.ceil(len(clause) * 0.5))


def _source_identity(metadata: dict, requested: str) -> str | None:
    def names(value: str) -> set[str]:
        normalized = _fold_ascii(value).strip(' "\u201c\u201d').replace("\\", "/").casefold()
        filename = normalized.rsplit("/", 1)[-1]
        stem = re.sub(r"\.(?:pdf|epub|docx?|md|txt|html?|xlsx?)$", "", filename)
        return {normalized, filename, stem} - {""}

    def _matches_ref(meta_value: str, req_value: str) -> bool:
        m_names = names(meta_value)
        r_names = names(req_value)
        if m_names & r_names:
            return True
        m_stem = max(m_names, key=len, default="")
        req_codes = re.findall(r"[a-z0-9][a-z0-9_-]{2,}", _fold_ascii(req_value).casefold())
        for code in req_codes:
            if len(code) >= 4 and ("_" in code or any(ch.isdigit() for ch in code)):
                if any(
                    cand == code or cand.startswith((code + "_", code + "-", code + " "))
                    for cand in m_names
                ):
                    return True
        req_tokens = [
            w
            for w in re.findall(r"[a-z]{4,}", _fold_ascii(req_value).casefold())
            if f"word:{w}" not in _EN_ABSTENTION_STOPWORDS
        ]
        if len(req_tokens) >= 2:
            hits = sum(1 for tok in req_tokens if tok in m_stem)
            if hits >= min(2, len(req_tokens)):
                return True
        return False

    fields = [
        value
        for key in ("document_key", "file_path", "file_name", "material_id", "title", "source")
        if isinstance((value := metadata.get(key)), str) and value
    ]
    if fields and any(_matches_ref(value, requested) for value in fields):
        return fields[0]
    return None


def _scoped_clause_support(query: str, nodes: list[Any], floor: float | None) -> bool:
    frame = _EN_SOURCE_FRAME_RE.match(query)
    if floor is None or not frame:
        return False
    subject = query[frame.end() :]
    clauses = [words for part in _CLAUSE_SPLIT.split(subject) if (words := _clause_words(part))]
    if len(clauses) < 2:
        return False
    identities = set()
    passages = []
    for hit in nodes:
        node = getattr(hit, "node", hit)
        metadata = getattr(node, "metadata", None)
        identity = (
            _source_identity(metadata, frame["source_ref"]) if isinstance(metadata, dict) else None
        )
        if not identity:
            continue
        identities.add(identity)
        score = getattr(hit, "score", None)
        if not isinstance(score, (int, float)) or not math.isfinite(score) or score < floor:
            continue
        if isinstance(hit, _CrossEncoderHit) and score > 1:
            continue
        words = _clause_words(node.get_content(metadata_mode=MetadataMode.NONE))
        passages.append((set(words), set(zip(words, words[1:]))))
    if len(identities) != 1 or not passages:
        return False
    for words in clauses:
        required = set(words)
        pairs = set(zip(words, words[1:]))
        if not any(
            required <= terms and (not pairs or pairs & adjacent) for terms, adjacent in passages
        ):
            return False
    return True


def _node_supports_target_clause(
    target_text: str,
    nodes: list[Any],
    *,
    match_english_inflections: bool = False,
) -> bool:
    from .lexical_tokenizer import tokenize_lexical

    t_terms, t_trigrams, t_long = _extract_subject_terms(target_text)
    if not t_terms:
        return True
    has_non_generic = bool(t_terms - _GENERIC_ACADEMIC_EN_WORDS)
    t_distinctive = _distinctive_en_words(target_text, t_terms)
    is_pure_en = bool(not t_trigrams)
    clauses: list[set[str]] = []
    cap_names: set[str] = set()
    if is_pure_en:
        parts = _CLAUSE_SPLIT.split(target_text)
        if len(parts) > 1:
            clauses.extend(set(_clause_words(part)) for part in parts)
        for tail in _PREP_SPLIT.split(target_text)[1:]:
            stems = set(_clause_words(tail))
            if len(stems) >= 2:
                clauses.append(stems)
        cap_names = (
            set(_clause_words(" ".join(re.findall(r"\b[A-Z][A-Za-z]{2,}\b", _fold_ascii(target_text)))))
            - _NON_ENTITY_TITLE_WORDS
        )
    min_trigram_hits = 2 if len(t_trigrams) >= 3 else 1
    for item in nodes:
        node = getattr(item, "node", item)
        get_content = getattr(node, "get_content", None)
        text = get_content(metadata_mode=MetadataMode.NONE) if callable(get_content) else str(node)
        if cap_names or clauses:
            passage_stems = set(_clause_words(text))
            if not cap_names <= passage_stems or not all(
                _covers_clause(clause, passage_stems) for clause in clauses
            ):
                continue
        doc_tokens = tokenize_lexical(text)
        overlap = t_terms.intersection(doc_tokens)
        if match_english_inflections and is_pure_en and t_long:
            subject = {_en_stem_key(term[5:]) for term in t_terms if term.startswith("word:")}
            distinctive = {_en_stem_key(term[5:]) for term in t_distinctive}
            passage = {_en_stem_key(token[5:]) for token in set(doc_tokens) if token.startswith("word:")}
            shared = subject & passage
            nonwords = {term for term in t_terms if not term.startswith("word:")}
            if distinctive & shared and _has_en_long_coverage(shared, subject | nonwords):
                return True
        if not overlap:
            continue
        if has_non_generic and overlap.issubset(_GENERIC_ACADEMIC_EN_WORDS):
            continue
        if is_pure_en:
            if t_distinctive and not t_distinctive.intersection(overlap):
                continue
            if t_long:
                if _has_en_long_coverage(overlap, t_terms):
                    return True
            else:
                if t_distinctive:
                    dw_hits = t_distinctive.intersection(overlap)
                    if len(dw_hits) >= max(1, math.ceil(len(t_distinctive) * 0.50)):
                        return True
                elif len(overlap) / max(1, len(t_terms)) >= 0.50:
                    return True
            continue
        if t_distinctive and _has_distinctive_en_support(overlap, t_distinctive, t_trigrams):
            return True
        trigram_hits = len(t_trigrams & overlap)
        overlap_ratio = len(overlap) / max(1, len(t_terms))
        if trigram_hits >= min_trigram_hits or (len(overlap) > 3 and overlap_ratio >= 0.30):
            return True
    return False


def lexical_hit_supports_query(query: str, hit: Any) -> bool:
    """BM25 scores vary by corpus. Require subject coverage in the actual passage."""
    subject = re.sub(
        r"^\s*(?:which|what)\s+(?:values?|amounts?|balances?|results?|outcomes?|estimates?|conclusions?)"
        r"\s+(?:follow|follows|result|results)\s+from\s+",
        "",
        query,
        count=1,
        flags=re.I,
    )
    return _node_supports_target_clause(
        subject, [hit], match_english_inflections=True
    ) and not _lacks_grafted_target_support(query, [hit])


def _union_supports_framed_target(target: str, high_nodes: list[Any]) -> bool:
    from .lexical_tokenizer import tokenize_lexical

    if not high_nodes:
        return False
    texts: list[str] = []
    for item in high_nodes[:5]:
        node = getattr(item, "node", item)
        get_content = getattr(node, "get_content", None)
        texts.append(get_content(metadata_mode=MetadataMode.NONE) if callable(get_content) else str(node))
    union_text = "\n".join(texts)
    if not union_text.strip():
        return False

    t_terms, t_trigrams, t_long = _extract_subject_terms(target)
    if not t_terms:
        return True
    t_distinctive = _distinctive_en_words(target, t_terms)

    folded_target = _fold_ascii(target)
    folded_union_lower = _fold_ascii(union_text).casefold()
    union_stems = set(_clause_words(union_text))

    fiscal_codes = re.findall(r"\bfy\s*\d{4}e?\b", folded_target, flags=re.IGNORECASE)
    for fc in fiscal_codes:
        norm_fc = re.sub(r"\s+", "", fc).casefold()
        if norm_fc not in re.sub(r"\s+", "", folded_union_lower):
            return False
    modern_years = [y for y in re.findall(r"\b(202\d|203\d)\b", folded_target)]
    if modern_years and not all(y in folded_union_lower for y in modern_years):
        return False

    raw_codes = re.findall(
        r"\b(?:[A-Z]{3,}[0-9-]*|[A-Za-z]{2,}\d+(?:\.\d+)?|[A-Z]{2}\.\d+)\b", folded_target
    )
    codes = {
        c.casefold()
        for c in raw_codes
        if f"word:{c.casefold()}" not in _EN_ABSTENTION_STOPWORDS
        and f"word:{c.casefold()}" not in _GENERIC_ACADEMIC_EN_WORDS
    }
    if codes:
        code_hits = sum(
            1 for c in codes if c in folded_union_lower or _en_stem_key(c) in union_stems
        )
        if code_hits / len(codes) < 0.60:
            return False

    stripped_lead = re.sub(r"^\s*[A-Z][a-z]{2,}\b", "", folded_target, count=1)
    cap_words = re.findall(r"\b[A-Z][a-z]{2,}\b", stripped_lead)
    proper_stems = {
        _en_stem_key(w)
        for w in cap_words
        if f"word:{w.casefold()}" not in _EN_ABSTENTION_STOPWORDS
        and f"word:{w.casefold()}" not in _GENERIC_ACADEMIC_EN_WORDS
        and w.casefold() not in _NON_ENTITY_TITLE_WORDS
    }
    if proper_stems:
        proper_hits = sum(
            1 for ps in proper_stems if ps in union_stems or ps in folded_union_lower
        )
        if proper_hits / len(proper_stems) < 0.70:
            return False

    if not t_trigrams:
        clauses: list[set[str]] = []
        parts = _CLAUSE_SPLIT.split(target)
        if len(parts) > 1:
            clauses.extend(set(_clause_words(part)) for part in parts)
        for tail in _PREP_SPLIT.split(target)[1:]:
            stems = set(_clause_words(tail))
            if len(stems) >= 2:
                clauses.append(stems)
        node_stems_list = [set(_clause_words(t)) for t in texts]
        for clause in clauses:
            if clause and not any(_covers_clause(clause, ns) for ns in node_stems_list):
                return False
        if not clauses and len(proper_stems) >= 2:
            if not any(len(proper_stems & ns) >= 2 for ns in node_stems_list):
                return False

    if not t_trigrams:
        subject_stems = {
            _en_stem_key(t[5:])
            for t in t_terms
            if t.startswith("word:") and t not in _GENERIC_ACADEMIC_EN_WORDS
        }
        distinctive_stems = {_en_stem_key(t[5:]) for t in t_distinctive}
        if not subject_stems:
            return True
        shared = subject_stems & union_stems
        if distinctive_stems and not (distinctive_stems & union_stems):
            return False
        if len(subject_stems) <= 2:
            return len(shared) >= 1 and (len(shared) / len(subject_stems) >= 0.50)
        return len(shared) >= 2 and (len(shared) / len(subject_stems) >= 0.35)

    union_tokens = tokenize_lexical(union_text)
    overlap = t_terms.intersection(union_tokens)
    if not overlap:
        return False
    if t_distinctive and _has_distinctive_en_support(overlap, t_distinctive, t_trigrams):
        return True
    min_trigram_hits = 2 if len(t_trigrams) >= 3 else 1
    trigram_hits = len(t_trigrams & overlap)
    overlap_ratio = len(overlap) / max(1, len(t_terms))
    return trigram_hits >= min_trigram_hits or (len(overlap) > 3 and overlap_ratio >= 0.30)


def _supports_framed_explanation(
    target: str, nodes: list[Any], confidence_floor: float | None
) -> bool:
    if _node_supports_target_clause(target, nodes):
        return True
    if confidence_floor is None:
        return False
    eff_floor = min(confidence_floor, 0.50)
    high = [
        item
        for item in nodes
        if isinstance(getattr(item, "score", None), (int, float))
        and eff_floor <= item.score <= 1
    ]
    if not high:
        return False
    if _node_supports_target_clause(target, high, match_english_inflections=True):
        return True
    return _union_supports_framed_target(target, high)


def _lacks_grafted_target_support(
    query: str, nodes: list[Any], confidence_floor: float | None = None
) -> bool:
    quoted_targets = [
        m.group(1).strip() for m in _QUOTED_TARGET_RE.finditer(query or "") if m.group(1).strip()
    ]
    if quoted_targets:
        substantive_quoted = [
            qt
            for qt in quoted_targets
            if len(re.findall(r"[\u4e00-\u9fff]", qt)) >= 4
            or len(re.findall(r"[A-Za-z0-9]{3,}", qt)) >= 2
        ]
        metadata = [getattr(getattr(item, "node", item), "metadata", {}) for item in nodes]
        targets = [
            target
            for target in substantive_quoted
            if not any(
                isinstance(meta, dict) and _source_identity(meta, target) for meta in metadata
            )
        ]
        check_targets = targets or substantive_quoted
        if check_targets:
            supported = [
                _supports_framed_explanation(target, nodes, confidence_floor)
                for target in check_targets
            ]
            if targets and not all(supported):
                return True
            if not targets and not any(supported):
                return True

    stripped, had_frame = _strip_source_framing(query)
    if had_frame:
        frame = _EN_SOURCE_FRAME_RE.match(query)
        framed_nodes = nodes
        if frame:
            described = [
                (item, getattr(getattr(item, "node", item), "metadata", {})) for item in nodes
            ]
            identified = [
                (item, _source_identity(meta, frame["source_ref"]))
                for item, meta in described
                if isinstance(meta, dict)
            ]
            if any(identity for _, identity in identified):
                framed_nodes = [item for item, identity in identified if identity]
        t_terms, t_trigrams, t_long = _extract_subject_terms(stripped)
        t_distinctive = _distinctive_en_words(stripped, t_terms)
        if t_long or len(t_trigrams) >= 2 or len(t_distinctive) >= 2:
            if not _supports_framed_explanation(
                stripped, framed_nodes, confidence_floor
            ) and not _scoped_clause_support(query, nodes, confidence_floor):
                return True
    return False


def _extract_subject_terms(query: str) -> tuple[set[str], set[str], bool]:
    from .lexical_tokenizer import lexical_query_tokens

    subject = re.sub(r"^\s*(?:请(?:问|说明|解释|给出|介绍|查找)?|什么是)\s*", "", query)
    subject = re.sub(r"(?:的)?(?:定义(?:和出处)?|是什么|是什么意思)[？?。!！\s]*$", "", subject)
    terms = set(lexical_query_tokens(subject.strip() or query))
    if not terms:
        return set(), set(), False
    stripped = {t for t in terms if t not in _EN_ABSTENTION_STOPWORDS}
    if stripped:
        terms = stripped
    trigrams = {term for term in terms if term.startswith("c3:")}
    has_quoted_literal = any(mark in subject for mark in ("“", "「", "『", "《", '"'))
    non_stop_en_words = {
        t
        for t in terms
        if t.startswith("word:") and len(t) >= 8 and t not in _EN_ABSTENTION_STOPWORDS
    }
    distinct_non_generic_en = non_stop_en_words - _GENERIC_ACADEMIC_EN_WORDS
    has_formula_tokens = any(t.startswith(("expr:", "math:", "reference:")) for t in terms) or bool(
        _REAL_MATH_FORMULA_RE.search(subject)
    )
    has_formula = has_formula_tokens and len(trigrams) < 4 and len(non_stop_en_words) < 3
    is_en_long_phrase = not trigrams and len(non_stop_en_words) >= 3 and not has_formula
    is_mixed_long_phrase = (
        bool(trigrams)
        and not has_formula
        and (len(trigrams) >= 4 or (len(trigrams) + len(distinct_non_generic_en)) >= 4)
    )
    long_phrase = is_en_long_phrase or is_mixed_long_phrase
    if is_en_long_phrase:
        terms = {t for t in terms if not (t.startswith("word:") and len(t) < 8)}
    if long_phrase and not has_quoted_literal and trigrams:
        topic = _QUESTION_LINKS.sub(" ", subject)
        if topic != subject:
            topic_terms = set(lexical_query_tokens(topic))
            topic_trigrams = trigrams.intersection(topic_terms)
            if len(topic_trigrams) >= 4:
                terms.intersection_update(topic_terms)
                trigrams = topic_trigrams
        substantive_terms = {t for t in terms if _is_substantive_cjk_token(t)}
        substantive_trigrams = {t for t in trigrams if _is_substantive_cjk_token(t)}
        if substantive_trigrams:
            terms = substantive_terms
            trigrams = substantive_trigrams
    return terms, trigrams, long_phrase


def _has_en_long_coverage(overlap: set[str], terms: set[str]) -> bool:
    overlap_ratio = len(overlap) / max(1, len(terms))
    return (len(overlap) >= 3 and overlap_ratio >= 0.42) or (
        len(overlap) >= 2 and overlap_ratio >= 0.50
    )


def _en_stem_key(term: str) -> str:
    w = term[5:] if term.startswith("word:") else term
    w = _fold_ascii(w).casefold()
    if len(w) > 4 and w.endswith("ies"):
        w = w[:-3] + "y"
    elif len(w) > 4 and w.endswith(("ses", "xes", "zes", "ches", "shes")):
        w = w[:-2]
    elif len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is")):
        w = w[:-1]
    if len(w) > 5 and w.endswith("ing"):
        w = w[:-3]
    elif len(w) > 5 and w.endswith("ed") and not w.endswith("eed"):
        w = w[:-2]
    elif len(w) > 5 and w.endswith("ly"):
        w = w[:-2]
    return w


def _has_distinctive_en_support(
    overlap: set[str],
    distinctive_words: set[str],
    trigrams: set[str],
) -> bool:
    if not distinctive_words:
        return False
    dw_hits = distinctive_words.intersection(overlap)
    if not dw_hits:
        return False
    all_stems = {_en_stem_key(t) for t in distinctive_words}
    hit_stems = {_en_stem_key(t) for t in dw_hits}
    cjk_corroborated = bool(trigrams and trigrams.intersection(overlap))
    if len(all_stems) >= 2:
        stem_ratio = len(hit_stems) / len(all_stems)
        if trigrams and not cjk_corroborated:
            return len(hit_stems) >= 2 and stem_ratio >= 0.60
        if (len(hit_stems) >= 2 and stem_ratio >= 0.45) or (
            len(hit_stems) >= 3 and stem_ratio >= 0.35
        ):
            return True
        return cjk_corroborated
    if len(trigrams) >= 4:
        return cjk_corroborated
    return True


def _try_calibrated_abstention(
    query: str,
    nodes: list[Any],
    *,
    mode: str,
    reranker_model: str = "",
    embedder_model: str = "",
    **signals: Any,
) -> bool | None:
    if not nodes or not signals.get("dense_scores"):
        return None
    if os.getenv("DEEPTUTOR_ABSTENTION_CALIBRATOR", "1").strip() == "0":
        return None
    try:
        from deeptutor.services.rag.abstention_calibrator import predict_abstention

        raw_logits = [
            float(getattr(h, "raw_logit"))
            for h in nodes[:5]
            if isinstance(getattr(h, "raw_logit", None), (int, float))
            and math.isfinite(float(getattr(h, "raw_logit")))
        ]
        verdict = predict_abstention(
            query, nodes, mode=mode, reranker_model=reranker_model,
            embedder_model=embedder_model, ce_logits=raw_logits or None, **signals,
        )
        return bool(verdict[0]) if verdict is not None else None
    except Exception as exc:
        logger.debug("abstention calibrator skipped (%s); falling back to rule guard", exc)
        return None


def is_abstention_calibrator_active() -> bool:
    if os.getenv("DEEPTUTOR_ABSTENTION_CALIBRATOR", "1").strip() == "0":
        return False
    try:
        from deeptutor.services.rag.abstention_calibrator import load_calibrator

        return load_calibrator() is not None
    except Exception:
        return False


def lacks_source_support(
    query: str,
    ranked: list[Any],
    model_name: str,
    *,
    embedder_model: str = "",
    **signals: Any,
) -> bool:
    if not ranked:
        return False
    thresholds = _abstention_thresholds_for_model(model_name)
    if thresholds:
        calibrated = _try_calibrated_abstention(
            query, ranked, mode="rerank_28d", reranker_model=model_name,
            embedder_model=embedder_model, **signals,
        )
        if calibrated is not None:
            return calibrated
        return _evaluate_source_support(query, ranked, thresholds=thresholds)
    if embedder_model:
        calibrated = _try_calibrated_abstention(
            query, ranked, mode="hybrid_22d", reranker_model=model_name,
            embedder_model=embedder_model, **signals,
        )
        if calibrated is not None:
            return calibrated
    return False


def lacks_hybrid_source_support(
    query: str,
    nodes: list[Any],
    *,
    min_score_floor: float = 0.30,
    embedder_model: str = "",
    **signals: Any,
) -> bool:
    calibrated = _try_calibrated_abstention(
        query, nodes, mode="hybrid_22d", embedder_model=embedder_model, **signals,
    )
    if calibrated is not None:
        return calibrated
    return _evaluate_source_support(query, nodes, min_score_floor=min_score_floor)


def _evaluate_source_support(
    query: str,
    nodes: list[Any],
    *,
    thresholds: tuple[float, float] | None = None,
    min_score_floor: float = 0.30,
) -> bool:
    from .lexical_tokenizer import tokenize_lexical

    if not nodes:
        return True
    terms, trigrams, long_phrase = _extract_subject_terms(query)
    if not terms:
        return False
    has_non_generic = bool(terms - _GENERIC_ACADEMIC_EN_WORDS)
    is_pure_en_long = bool(long_phrase and not trigrams)
    floor = max(min_score_floor, 0.48) if is_pure_en_long else min_score_floor
    if _lacks_grafted_target_support(query, nodes, confidence_floor=0.8 if thresholds else floor):
        return True
    if thresholds is not None:
        ceiling = thresholds[0] if long_phrase else min(thresholds)
        if any(
            not isinstance(hit, _CrossEncoderHit)
            or hit.score is None
            or not 0 <= hit.score < ceiling
            for hit in nodes
        ):
            return False
    else:
        if any(
            getattr(item, "score", None) is None
            or not math.isfinite(float(item.score))
            or float(item.score) >= floor
            for item in nodes
        ):
            return False
    distinctive_words = _distinctive_en_words(query, terms)
    min_trigram_hits = 2 if len(trigrams) >= 4 else 1
    for item in nodes:
        node = getattr(item, "node", item)
        get_content = getattr(node, "get_content", None)
        text = get_content(metadata_mode=MetadataMode.NONE) if callable(get_content) else str(node)
        overlap = terms.intersection(tokenize_lexical(text))
        if not overlap:
            continue
        if has_non_generic and overlap.issubset(_GENERIC_ACADEMIC_EN_WORDS):
            continue
        if not long_phrase:
            return False
        overlap_ratio = len(overlap) / max(1, len(terms))
        if is_pure_en_long:
            if _has_en_long_coverage(overlap, terms):
                return False
            continue
        if _has_distinctive_en_support(overlap, distinctive_words, trigrams):
            return False
        trigram_hits = len(trigrams & overlap)
        if (len(overlap) > 3 and overlap_ratio >= 0.18) or trigram_hits >= min_trigram_hits:
            return False
    return True


def rerank_nodes(
    query: str,
    nodes: list[Any],
    *,
    top_k: int,
    model_name: str,
    loader: Callable[[str], Any] | None = None,
    windowing: bool | None = None,
    api_url: str = "",
    api_key: str = "",
) -> list[Any]:
    """Rerank via explicit cloud API, local sidecar service, or injected loader."""
    if windowing is not None and type(windowing) is not bool:
        raise ValueError("windowing must be a boolean or None")
    requested = max(1, int(top_k))
    if not query or not nodes or not model_name:
        return nodes[:requested]

    explicit_url = (api_url or "").strip()
    explicit_key = (api_key or "").strip()

    if loader is None and explicit_url:
        wire = _detect_rerank_wire_format(explicit_url)
        try:
            documents = [node.node.get_content(metadata_mode=MetadataMode.LLM) for node in nodes]
            logits = _remote_rerank_logits(
                explicit_url,
                query,
                documents,
                model_name,
                api_key=explicit_key,
                cloud_mode=True,
            )
            ranked = sorted(
                ((index, score) for index, score in enumerate(logits) if math.isfinite(score)),
                key=lambda item: item[1],
                reverse=True,
            )[:requested]
            _record_cloud_rerank_health(ok=True, wire_format=wire)
            if not ranked:
                return nodes[:requested]
            return [
                _CrossEncoderHit(node=nodes[index].node, score=_sigmoid(score), raw_logit=float(score))
                for index, score in ranked
            ]
        except Exception as exc:
            _record_cloud_rerank_health(
                ok=False,
                wire_format=wire,
                error=type(exc).__name__,
            )
            logger.warning(
                "Cloud reranker (%s) failed (%s); failing open to first-stage retrieval",
                wire,
                type(exc).__name__,
            )
            return nodes[:requested]

    if loader is None and remote_rerank_enabled():
        import urllib.error

        url = remote_rerank_url()
        is_loopback = _is_loopback_rerank_url(url)
        endpoint_key = _rerank_endpoint_key(url) if is_loopback else None
        policy = None
        is_half_open_probe = False
        try:
            policy = _local_rerank_policy(url, model_name)
            _window_request_enabled(url, model_name, policy, windowing)
            if is_loopback and policy is None:
                breaker_open, is_half_open_probe = _acquire_rerank_breaker_slot(endpoint_key)
                if breaker_open:
                    logger.warning(
                        "remote reranker loopback circuit breaker open for %s; falling back to first-stage retrieval",
                        url,
                    )
                    return _ORIGINAL_RERANK_NODES(
                        query, nodes, top_k=top_k, model_name=model_name, loader=loader
                    )
            mode = MetadataMode.NONE if policy is not None else MetadataMode.LLM
            documents = [node.node.get_content(metadata_mode=mode) for node in nodes]
            options: dict[str, Any] = {"_local_policy": policy} if policy is not None else {}
            if windowing is not None:
                options["windowing"] = windowing
            if explicit_key:
                options["api_key"] = explicit_key
            logits = _remote_rerank_logits(url, query, documents, model_name, **options)
            if is_loopback:
                _reset_rerank_breaker(endpoint_key)
            if len(logits) != len(nodes):
                raise ValueError(
                    "remote reranker returned %d scores for %d candidates"
                    % (len(logits), len(nodes))
                )
            ranked = sorted(
                ((index, score) for index, score in enumerate(logits) if math.isfinite(score)),
                key=lambda item: item[1],
                reverse=True,
            )[:requested]
            return [
                _CrossEncoderHit(node=nodes[index].node, score=_sigmoid(score), raw_logit=float(score))
                for index, score in ranked
            ]
        except LocalRerankProtocolError:
            raise
        except Exception as exc:
            if policy is not None:
                raise LocalRerankProtocolError(
                    "Negotiated local reranking failed; no in-process fallback was attempted"
                ) from None
            if (
                is_loopback
                and not isinstance(exc, urllib.error.HTTPError)
                and isinstance(exc, (OSError, urllib.error.URLError, TimeoutError))
            ):
                _trip_rerank_breaker(endpoint_key)
            logger.warning(
                "remote reranker unusable (%s); returning first-stage retrieval",
                type(exc).__name__,
            )
        finally:
            if is_half_open_probe:
                _release_rerank_half_open_probe(endpoint_key)

    return _ORIGINAL_RERANK_NODES(query, nodes, top_k=top_k, model_name=model_name, loader=loader)


__all__ = [
    "LocalRerankProtocolError", "_CrossEncoderHit", "_distinctive_en_words", "_en_stem_key",
    "_extract_subject_terms", "_fold_ascii", "_source_identity", "_strip_source_framing",
    "_validate_rerank_endpoint_url", "clear_reranker_cache", "get_cloud_rerank_health",
    "is_abstention_calibrator_active", "lacks_hybrid_source_support", "lacks_source_support",
    "lexical_hit_supports_query", "probe_cloud_rerank", "remote_rerank_enabled",
    "remote_rerank_url", "rerank_nodes",
]
