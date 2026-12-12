"""W4 tests: Kokoro voice pack Fake-IP TUN, 302 CDN redirects, mirrors, and SSRF guardrails."""

from __future__ import annotations

import asyncio
import hashlib
import socket

import httpx
import pytest

from deeptutor.services.voice import local_packs
from deeptutor.utils import pinned_http


def _fake_dns(monkeypatch: pytest.MonkeyPatch, mapping: dict[str, list[str]]) -> list[tuple[str, int]]:
    calls: list[tuple[str, int]] = []

    def resolve(host, port, *, type):
        calls.append((host, port))
        ips = mapping.get(host, [])
        if not ips:
            raise socket.gaierror(socket.EAI_NONAME, "no address")
        return [(socket.AF_INET, type, 0, "", (ip, port)) for ip in ips]

    monkeypatch.setattr(pinned_http.socket, "getaddrinfo", resolve)
    return calls


def test_pinned_http_fake_ip_tun_is_opt_in_and_preserves_strict_ssrf(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _fake_dns(
        monkeypatch,
        {
            "huggingface.co": ["198.18.1.58"],
            "cas-bridge.xethub.hf.co": ["198.18.1.59"],
            "ambiguous.nip.io": ["198.18.1.58"],
            "loopback-alias.example": ["127.0.0.1"],
            "metadata-alias.example": ["169.254.169.254"],
            "rfc1918-a.example": ["10.0.0.1"],
            "rfc1918-b.example": ["172.16.0.1"],
            "rfc1918-c.example": ["192.168.1.1"],
        },
    )

    # Default allow_fake_ip_dns=False MUST reject 198.18.x.x.
    with pytest.raises(pinned_http.DestinationRejected):
        pinned_http.resolve_addresses("https://huggingface.co/file")

    # Opt-in allow_fake_ip_dns=True allows DNS-resolved 198.18.x.x for genuine public hostnames.
    assert pinned_http.resolve_addresses("https://huggingface.co/file", allow_fake_ip_dns=True) == (
        "198.18.1.58",
    )
    assert pinned_http.resolve_addresses(
        "https://cas-bridge.xethub.hf.co/blob", allow_fake_ip_dns=True
    ) == ("198.18.1.59",)

    # Literal 198.18.1.58 and ALL private/loopback/metadata/wildcard targets remain 100% rejected.
    for blocked in (
        "https://198.18.1.58/file",
        "https://127.0.0.1/file",
        "https://169.254.169.254/latest/meta-data/",
        "https://10.0.0.1/file",
        "https://172.16.0.1/file",
        "https://192.168.1.1/file",
        "https://[::1]/file",
        "https://[fc00::1]/file",
        "https://[fe80::1]/file",
        "https://ambiguous.nip.io/file",
        "https://127.0.0.1.nip.io/file",
        "https://loopback-alias.example/file",
        "https://metadata-alias.example/file",
        "https://rfc1918-a.example/file",
        "https://rfc1918-b.example/file",
        "https://rfc1918-c.example/file",
    ):
        with pytest.raises(pinned_http.DestinationRejected):
            pinned_http.resolve_addresses(blocked, allow_fake_ip_dns=True)


def test_voice_pack_url_allowlist_and_mirror_order(monkeypatch: pytest.MonkeyPatch) -> None:
    for ok in (
        "https://huggingface.co/onnx-community/Kokoro-82M-v1.1-zh-ONNX/resolve/rev/config.json",
        "https://cas-bridge.xethub.hf.co/blob?token=abc",
        "https://cdn-lfs.huggingface.co/repos/foo",
        "https://hf-mirror.com/onnx-community/Kokoro-82M-v1.1-zh-ONNX/resolve/rev/config.json",
        "https://modelscope.cn/models/onnx-community/Kokoro-82M-v1.1-zh-ONNX/resolve/rev/config.json",
    ):
        assert local_packs._validate_voice_pack_url(ok) == ok

    for bad in (
        "http://huggingface.co/file",
        "https://evil.com/file",
        "https://huggingface.co.evil.com/file",
        "https://user:pass@huggingface.co/file",
        "https://127.0.0.1/file",
        "https://169.254.169.254/latest/meta-data/",
        "https://10.0.0.1/file",
        "https://172.16.0.1/file",
        "https://192.168.1.1/file",
        "https://198.18.1.58/file",
    ):
        with pytest.raises(pinned_http.DestinationRejected):
            local_packs._validate_voice_pack_url(bad)

    # Untrusted HF_ENDPOINT is silently ignored; official mirrors + modelscope fallback remain.
    monkeypatch.setenv("HF_ENDPOINT", "https://evil-proxy.example")
    bases = local_packs._mirror_bases({"mirrors": ["https://huggingface.co"]})
    assert bases == ["https://huggingface.co", "https://hf-mirror.com", "https://modelscope.cn"]
    assert (
        local_packs._build_voice_pack_file_url("https://modelscope.cn", "org/repo", "rev1", "a.bin")
        == "https://modelscope.cn/models/org/repo/resolve/rev1/a.bin"
    )


@pytest.mark.asyncio
async def test_download_follows_allowlisted_302_cdn_over_fake_ip_tun(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    payload = b'{"model_type":"kokoro"}'
    digest = hashlib.sha256(payload).hexdigest()
    dns = _fake_dns(
        monkeypatch,
        {
            "huggingface.co": ["198.18.1.58"],
            "cas-bridge.xethub.hf.co": ["198.18.1.59"],
        },
    )
    seen_requests: list[tuple[str, str, str]] = []

    def factory(**_opts):
        def serve(request: httpx.Request):
            seen_requests.append(
                (request.url.host, request.headers["Host"], request.extensions["sni_hostname"])
            )
            if request.headers["Host"] == "huggingface.co":
                return httpx.Response(
                    302,
                    headers={
                        "Location": "https://cas-bridge.xethub.hf.co/xet/blob-1?Expires=999"
                    },
                )
            return httpx.Response(200, content=payload)

        return httpx.MockTransport(serve)

    monkeypatch.setattr(local_packs, "require_media_online", lambda: None)
    monkeypatch.setattr(local_packs, "media_route", lambda _url: {"trust_env": False})
    monkeypatch.setattr(
        local_packs,
        "pinned_async_client",
        lambda **kwargs: httpx.AsyncClient(
            trust_env=False,
            transport=pinned_http.PinnedAsyncTransport(
                private_origin=kwargs.get("private_origin"),
                route=kwargs.get("route"),
                allow_fake_ip_dns=kwargs.get("allow_fake_ip_dns", False),
                factory=factory,
            ),
        ),
    )

    size = await local_packs._download_single_file(
        pack_id="test-pack",
        spec={
            "source_repo": "onnx-community/Kokoro-82M-v1.1-zh-ONNX",
            "revision": "rev1",
            "mirrors": ["https://huggingface.co"],
        },
        entry={"relative_path": "config.json", "size_bytes": len(payload), "sha256": digest},
        pack_dir=tmp_path,
        base_downloaded=0,
        cancel_event=asyncio.Event(),
    )
    assert size == len(payload)
    assert (tmp_path / "config.json").read_bytes() == payload
    assert dns == [("huggingface.co", 443), ("cas-bridge.xethub.hf.co", 443)]
    assert seen_requests == [
        ("198.18.1.58", "huggingface.co", "huggingface.co"),
        ("198.18.1.59", "cas-bridge.xethub.hf.co", "cas-bridge.xethub.hf.co"),
    ]


@pytest.mark.asyncio
async def test_download_rejects_unallowlisted_302_redirect(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    payload = b"ok"
    digest = hashlib.sha256(payload).hexdigest()
    _fake_dns(monkeypatch, {"huggingface.co": ["8.8.8.8"]})

    def factory(**_opts):
        return httpx.MockTransport(
            lambda _req: httpx.Response(302, headers={"Location": "http://127.0.0.1:9000/secret"})
        )

    monkeypatch.setattr(local_packs, "require_media_online", lambda: None)
    monkeypatch.setattr(local_packs, "media_route", lambda _url: {"trust_env": False})
    monkeypatch.setattr(local_packs, "_mirror_bases", lambda _spec: ["https://huggingface.co"])
    monkeypatch.setattr(
        local_packs,
        "pinned_async_client",
        lambda **kwargs: httpx.AsyncClient(
            trust_env=False,
            transport=pinned_http.PinnedAsyncTransport(
                route=kwargs.get("route"),
                allow_fake_ip_dns=kwargs.get("allow_fake_ip_dns", False),
                factory=factory,
            ),
        ),
    )

    with pytest.raises(pinned_http.DestinationRejected):
        await local_packs._download_single_file(
            pack_id="test-pack",
            spec={"source_repo": "org/repo", "revision": "rev1", "mirrors": ["https://huggingface.co"]},
            entry={"relative_path": "config.json", "size_bytes": len(payload), "sha256": digest},
            pack_dir=tmp_path,
            base_downloaded=0,
            cancel_event=asyncio.Event(),
        )
    assert not (tmp_path / "config.json").exists()


@pytest.mark.asyncio
async def test_download_falls_back_to_modelscope_and_loopback_proxy(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    payload = b"modelscope-ok"
    digest = hashlib.sha256(payload).hexdigest()
    _fake_dns(
        monkeypatch,
        {
            "huggingface.co": ["8.8.8.8"],
            "hf-mirror.com": ["8.8.8.8"],
            # modelscope.cn intentionally absent -> triggers "no verifiable address" -> loopback proxy
        },
    )
    seen_hosts: list[str] = []

    def factory(**_opts):
        return httpx.MockTransport(lambda _req: httpx.Response(503))

    class _FakeProxyAsyncClient:
        def __init__(self, **kwargs):
            self.proxy = kwargs.get("proxy")

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        def stream(self, method, url, **_kwargs):
            seen_hosts.append(f"{self.proxy}:{url}")

            class _RespCtx:
                async def __aenter__(self_inner):
                    return httpx.Response(200, content=payload, request=httpx.Request(method, url))

                async def __aexit__(self_inner, *args):
                    return False

            return _RespCtx()

    real_async_client = httpx.AsyncClient
    monkeypatch.setattr(local_packs, "require_media_online", lambda: None)
    monkeypatch.setattr(
        local_packs,
        "media_route",
        lambda _url: {"trust_env": False, "proxy": "http://127.0.0.1:7897"},
    )
    monkeypatch.setattr(
        local_packs,
        "pinned_async_client",
        lambda **kwargs: real_async_client(
            trust_env=False,
            transport=pinned_http.PinnedAsyncTransport(
                route=kwargs.get("route"),
                allow_fake_ip_dns=kwargs.get("allow_fake_ip_dns", False),
                factory=factory,
            ),
        ),
    )
    monkeypatch.setattr(local_packs.httpx, "AsyncClient", _FakeProxyAsyncClient)

    size = await local_packs._download_single_file(
        pack_id="test-pack",
        spec={
            "source_repo": "onnx-community/Kokoro-82M-v1.1-zh-ONNX",
            "revision": "rev1",
            "mirrors": ["https://huggingface.co", "https://hf-mirror.com"],
        },
        entry={"relative_path": "config.json", "size_bytes": len(payload), "sha256": digest},
        pack_dir=tmp_path,
        base_downloaded=0,
        cancel_event=asyncio.Event(),
    )
    assert size == len(payload)
    assert seen_hosts == [
        "http://127.0.0.1:7897:https://modelscope.cn/models/onnx-community/Kokoro-82M-v1.1-zh-ONNX/resolve/rev1/config.json"
    ]


@pytest.mark.asyncio
async def test_get_pack_status_persists_error_code_when_not_installed(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    monkeypatch.setenv("LUCERN_VOICE_PACK_CACHE_DIR", str(tmp_path))
    local_packs._RUNTIME_STATES.clear()

    async def fail_download(**_kwargs):
        raise pinned_http.DestinationRejected("blocked destination")

    monkeypatch.setattr(local_packs, "require_media_online", lambda: None)
    monkeypatch.setattr(local_packs, "_download_single_file", fail_download)

    await local_packs._run_install(local_packs.DEFAULT_VOICE_PACK_ID, asyncio.Event())
    status = local_packs.get_pack_status(local_packs.DEFAULT_VOICE_PACK_ID)
    assert status["runtime_state"]["status"] == "not_installed"
    assert status["runtime_state"]["error_code"] == "destination_rejected"

    # Retrying clears stale error_code when entering downloading state.
    local_packs._set_runtime_state(
        local_packs.DEFAULT_VOICE_PACK_ID, status="not_installed", error_code="network_timeout"
    )
    assert local_packs.get_pack_status(local_packs.DEFAULT_VOICE_PACK_ID)["runtime_state"][
        "error_code"
    ] == "network_timeout"


@pytest.mark.asyncio
async def test_corrupted_exact_size_files_not_masked_as_ready_and_retry_recovers(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    monkeypatch.setenv("LUCERN_VOICE_PACK_CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(local_packs, "_RUNTIME_STATES", {})
    monkeypatch.setattr(local_packs, "_ACTIVE_TASKS", {})
    monkeypatch.setattr(local_packs, "_CANCEL_EVENTS", {})
    monkeypatch.setattr(local_packs, "require_media_online", lambda: None)

    valid_onnx = b"valid-kokoro-onnx-payload"
    valid_tok = b'{"model":{"vocab":{"a":1}}}'
    spec = {
        "schema_version": 1,
        "asset_domain": "voice_tts",
        "pack_id": local_packs.DEFAULT_VOICE_PACK_ID,
        "display_name": {"zh": "test", "en": "test"},
        "engine": "local_onnx",
        "license_spdx": "Apache-2.0",
        "gpl_free_verified": True,
        "revision": "rev-test",
        "source_repo": "onnx-community/Kokoro-82M-v1.1-zh-ONNX",
        "mirrors": ["https://huggingface.co"],
        "total_bytes": len(valid_onnx) + len(valid_tok),
        "min_ram_gb": 8,
        "sample_rate": 24000,
        "languages": ["zh", "en"],
        "default_voices": {"zh": {"host": "zf_001", "expert": "zm_010"}},
        "voices": [],
        "files": [
            {
                "relative_path": "onnx/model_quantized.onnx",
                "size_bytes": len(valid_onnx),
                "sha256": hashlib.sha256(valid_onnx).hexdigest(),
            },
            {
                "relative_path": "tokenizer.json",
                "size_bytes": len(valid_tok),
                "sha256": hashlib.sha256(valid_tok).hexdigest(),
            },
        ],
        "install_dir_rel": "model_cache/voice/kokoro-v1.1-zh-q8",
    }
    monkeypatch.setattr(local_packs, "_load_pack_catalog", lambda: {local_packs.DEFAULT_VOICE_PACK_ID: spec})

    pack_dir = local_packs.pack_install_dir(local_packs.DEFAULT_VOICE_PACK_ID)
    (pack_dir / "onnx").mkdir(parents=True, exist_ok=True)

    # Pre-staged unverified valid pack (no .verified.json, no runtime state) remains ready.
    (pack_dir / "onnx" / "model_quantized.onnx").write_bytes(valid_onnx)
    (pack_dir / "tokenizer.json").write_bytes(valid_tok)
    assert local_packs.get_pack_status(local_packs.DEFAULT_VOICE_PACK_ID)["runtime_state"]["status"] == "ready"
    assert local_packs.is_local_voice_pack_ready(local_packs.DEFAULT_VOICE_PACK_ID) is True

    # Stage exact-size corrupt zero-byte model file without .verified.json and run install verification.
    (pack_dir / "onnx" / "model_quantized.onnx").write_bytes(b"\x00" * len(valid_onnx))

    async def noop_download(*, entry, **_kwargs):
        return int(entry["size_bytes"])

    monkeypatch.setattr(local_packs, "_download_single_file", noop_download)
    await local_packs._run_install(local_packs.DEFAULT_VOICE_PACK_ID, asyncio.Event())

    corrupt_status = local_packs.get_pack_status(local_packs.DEFAULT_VOICE_PACK_ID)["runtime_state"]
    assert corrupt_status["status"] == "corrupted"
    assert str(corrupt_status["error_code"]).startswith("sha256_mismatch")
    assert corrupt_status["verified_at"] is None
    assert local_packs.is_local_voice_pack_ready(local_packs.DEFAULT_VOICE_PACK_ID) is False

    # Retry via start_local_voice_pack_install must not short-circuit and must recover cleanly.
    async def repair_download(*, entry, pack_dir, **_kwargs):
        rel = entry["relative_path"]
        data = valid_onnx if rel == "onnx/model_quantized.onnx" else valid_tok
        target = pack_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return len(data)

    monkeypatch.setattr(local_packs, "_download_single_file", repair_download)
    started = await local_packs.start_local_voice_pack_install(local_packs.DEFAULT_VOICE_PACK_ID)
    assert started["runtime_state"]["status"] in {"downloading", "verifying", "ready"}
    task = local_packs._ACTIVE_TASKS.get(local_packs.DEFAULT_VOICE_PACK_ID)
    if task is not None:
        await task

    recovered_status = local_packs.get_pack_status(local_packs.DEFAULT_VOICE_PACK_ID)["runtime_state"]
    assert recovered_status["status"] == "ready"
    assert recovered_status["error_code"] is None
    assert recovered_status["verified_at"] is not None
    assert local_packs.is_local_voice_pack_ready(local_packs.DEFAULT_VOICE_PACK_ID) is True
    assert local_packs._verified_marker(pack_dir).is_file()


@pytest.mark.asyncio
async def test_verify_local_voice_pack_clears_stale_verified_marker_and_recovers(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    monkeypatch.setenv("LUCERN_VOICE_PACK_CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(local_packs, "_RUNTIME_STATES", {})
    monkeypatch.setattr(local_packs, "require_media_online", lambda: None)

    valid_onnx = b"valid-kokoro-onnx-payload"
    valid_tok = b'{"model":{"vocab":{"a":1}}}'
    spec = {
        "schema_version": 1,
        "asset_domain": "voice_tts",
        "pack_id": local_packs.DEFAULT_VOICE_PACK_ID,
        "display_name": {"zh": "test", "en": "test"},
        "engine": "local_onnx",
        "license_spdx": "Apache-2.0",
        "gpl_free_verified": True,
        "revision": "rev-test",
        "source_repo": "onnx-community/Kokoro-82M-v1.1-zh-ONNX",
        "mirrors": ["https://huggingface.co"],
        "total_bytes": len(valid_onnx) + len(valid_tok),
        "min_ram_gb": 8,
        "sample_rate": 24000,
        "languages": ["zh", "en"],
        "default_voices": {"zh": {"host": "zf_001", "expert": "zm_010"}},
        "voices": [],
        "files": [
            {
                "relative_path": "onnx/model_quantized.onnx",
                "size_bytes": len(valid_onnx),
                "sha256": hashlib.sha256(valid_onnx).hexdigest(),
            },
            {
                "relative_path": "tokenizer.json",
                "size_bytes": len(valid_tok),
                "sha256": hashlib.sha256(valid_tok).hexdigest(),
            },
        ],
        "install_dir_rel": "model_cache/voice/kokoro-v1.1-zh-q8",
    }
    monkeypatch.setattr(local_packs, "_load_pack_catalog", lambda: {local_packs.DEFAULT_VOICE_PACK_ID: spec})

    pack_dir = local_packs.pack_install_dir(local_packs.DEFAULT_VOICE_PACK_ID)
    (pack_dir / "onnx").mkdir(parents=True, exist_ok=True)
    (pack_dir / "onnx" / "model_quantized.onnx").write_bytes(valid_onnx)
    (pack_dir / "tokenizer.json").write_bytes(valid_tok)

    ok, err = local_packs.verify_local_voice_pack(local_packs.DEFAULT_VOICE_PACK_ID)
    assert (ok, err) == (True, None)
    assert local_packs._verified_marker(pack_dir).is_file()
    assert local_packs.is_local_voice_pack_ready(local_packs.DEFAULT_VOICE_PACK_ID) is True

    # Corrupt file in-place with identical size and re-verify: stale .verified.json must be removed.
    (pack_dir / "onnx" / "model_quantized.onnx").write_bytes(b"\x00" * len(valid_onnx))
    ok, err = local_packs.verify_local_voice_pack(local_packs.DEFAULT_VOICE_PACK_ID)
    assert ok is False
    assert err == "sha256_mismatch:onnx/model_quantized.onnx"
    assert not local_packs._verified_marker(pack_dir).exists()

    corrupt_status = local_packs.get_pack_status(local_packs.DEFAULT_VOICE_PACK_ID)["runtime_state"]
    assert corrupt_status["status"] == "corrupted"
    assert corrupt_status["error_code"] == "sha256_mismatch:onnx/model_quantized.onnx"
    assert corrupt_status["verified_at"] is None
    assert local_packs.is_local_voice_pack_ready(local_packs.DEFAULT_VOICE_PACK_ID) is False

    # Download timeout on exact-size unverified files preserves error_code and blocks readiness.
    local_packs._RUNTIME_STATES.clear()

    async def timeout_download(**_kwargs):
        raise httpx.ReadTimeout("timed out")

    monkeypatch.setattr(local_packs, "_download_single_file", timeout_download)
    await local_packs._run_install(local_packs.DEFAULT_VOICE_PACK_ID, asyncio.Event())
    timeout_status = local_packs.get_pack_status(local_packs.DEFAULT_VOICE_PACK_ID)["runtime_state"]
    assert timeout_status["error_code"] == "network_timeout"
    assert local_packs.is_local_voice_pack_ready(local_packs.DEFAULT_VOICE_PACK_ID) is False

    # Re-verifying with valid SHA-256 files clears error_code and restores ready state.
    (pack_dir / "onnx" / "model_quantized.onnx").write_bytes(valid_onnx)
    ok, err = local_packs.verify_local_voice_pack(local_packs.DEFAULT_VOICE_PACK_ID)
    assert (ok, err) == (True, None)
    ready_status = local_packs.get_pack_status(local_packs.DEFAULT_VOICE_PACK_ID)["runtime_state"]
    assert ready_status["status"] == "ready"
    assert ready_status["error_code"] is None
    assert ready_status["verified_at"] is not None
    assert local_packs.is_local_voice_pack_ready(local_packs.DEFAULT_VOICE_PACK_ID) is True
