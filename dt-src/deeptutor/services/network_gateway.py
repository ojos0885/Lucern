"""Route application traffic through the device's configured connection."""

from __future__ import annotations

import hashlib
from pathlib import Path
import threading
from urllib.parse import urlsplit

from deeptutor.services.file_io import file_write_lock
from deeptutor.services.network_gateway_store import MODES, GatewayError, GatewayStore, local_proxy


class NetworkGateway:
    def __init__(self, root: Path):
        self.store = GatewayStore(root)
        self.lock = threading.Lock()

    def config(self) -> dict:
        return self.store.load()

    def status(self) -> dict:
        return self.config()

    def smart_domestic_direct_enabled(self) -> bool:
        return self.config()["smart_domestic_direct"]

    def change(
        self,
        *,
        revision: str,
        mode: str,
        onboarding: str | None = None,
        local_proxy_url: str | None = None,
        smart_domestic_direct: bool | None = None,
    ) -> dict:
        if mode not in MODES or onboarding not in {None, "done", "skipped"}:
            raise GatewayError("invalid_mode")
        with self.lock, file_write_lock(self.store.path):
            current = self.config()
            if revision != current["revision"]:
                raise GatewayError("settings_changed")
            address = (
                current["local_proxy_url"] if local_proxy_url is None else local_proxy_url.strip()
            )
            if mode == "local_proxy" or address:
                address = local_proxy(address)
            return self.store.save(
                {
                    "mode": mode,
                    "local_proxy_url": address,
                    "onboarding": onboarding or current["onboarding"],
                    "smart_domestic_direct": mode == "smart_domestic_direct"
                    or (
                        current["smart_domestic_direct"]
                        if smart_domestic_direct is None
                        else smart_domestic_direct
                    ),
                }
            )

    def route(self, *, purpose: str = "model") -> dict:
        state = self.config()
        mode = state["mode"]
        if mode == "local_proxy" or (mode == "smart_domestic_direct" and state["local_proxy_url"]):
            return {"mode": "proxy", "proxy_url": local_proxy(state["local_proxy_url"])}
        return {"mode": "inherit" if mode == "smart_domestic_direct" else mode}

    def fingerprint(self) -> str:
        state = self.config()
        if state["mode"] == "inherit" and state["smart_domestic_direct"]:
            return ""
        return hashlib.sha256(str(tuple(state.values())).encode()).hexdigest()[:16]


_instances: dict[str, NetworkGateway] = {}
_instances_lock = threading.Lock()


def get_network_gateway() -> NetworkGateway:
    from deeptutor.services.config.loader import get_runtime_settings_dir

    root = get_runtime_settings_dir() / "network-gateway"
    with _instances_lock:
        key = str(root.resolve())
        if key not in _instances:
            _instances[key] = NetworkGateway(root)
        return _instances[key]


def gateway_fingerprint() -> str:
    return get_network_gateway().fingerprint()


def application_http_options(base_url: str | None = None) -> dict:
    from deeptutor.services.model_network import is_domestic_direct_host, is_loopback_host

    host = urlsplit(base_url or "").hostname
    if is_loopback_host(host):
        return {"trust_env": False}
    gateway = get_network_gateway()
    if is_domestic_direct_host(host) and gateway.smart_domestic_direct_enabled():
        return {"trust_env": False}
    route = gateway.route(purpose="web")
    if route["mode"] == "inherit":
        return {}
    return {"trust_env": False, "proxy": route.get("proxy_url")}
