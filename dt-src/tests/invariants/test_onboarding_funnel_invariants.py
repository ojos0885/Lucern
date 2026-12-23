import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from tests._pdf_fixtures import PdfFixture

# Fixed synthetic provider shapes for the local detector. These are never sent.
_EXAMPLE_HEX_KEY = "sk-" + "0123456789abcdef" * 2
_EXAMPLE_DIGITS = "1234567890" * 3


def test_model_readiness_tracks_the_settings_catalog(tmp_path, monkeypatch):
    from deeptutor.api.routers.onboarding import _is_llm_configured
    from deeptutor.services.config.model_catalog import ModelCatalogService
    from deeptutor.services.onboarding import readiness
    from deeptutor.services.settings.provider_edit import merge_provider_edit

    service = ModelCatalogService(tmp_path / "model_catalog.json")
    monkeypatch.setattr(readiness, "get_model_catalog_service", lambda: service)
    readiness.invalidate_model_readiness()
    assert not _is_llm_configured()
    profile = {
        "id": "local-class",
        "name": "Local lesson",
        "binding": "ollama",
        "provider": "ollama",
        "base_url": "http://127.0.0.1:11434/v1",
        "models": [{"id": "lesson", "model": "qwen2.5:3b"}],
    }
    service.apply(
        merge_provider_edit(service.load(), "llm", profile, active_model_id="lesson", activate=True)
    )
    assert _is_llm_configured()
    assert _is_llm_configured()


def test_catalog_prices_and_provider_destinations():
    from deeptutor.services import model_network
    from deeptutor.services.llm import usage_ledger
    from deeptutor.services.onboarding.free_tier_catalog import BY_ID, PROVIDERS
    from deeptutor.services.onboarding.zero_key_onboarding import detect_smart_paste

    source = Path(usage_ledger.__file__).parent / "builtin_cn_tariffs.json"
    rates = next(
        row["rates"]
        for row in json.loads(source.read_text(encoding="utf8"))
        if row["model"] == BY_ID["zhipu"].recommended_model
    )
    assert {float(v) for t in ("input", "output") for v in rates[t]} == {0}
    assert [
        p.id for p in PROVIDERS if p.region == "domestic" and p.tier_kind != "low_cost_paid"
    ] == ["zhipu", "siliconflow", "dashscope", "modelscope"]
    assert len([p for p in PROVIDERS if p.region == "international"]) == 4
    assert model_network.is_domestic_direct_host("api-inference.modelscope.cn")
    assert BY_ID["siliconflow-global"].base_url == "https://api.siliconflow.com/v1"
    assert BY_ID["openrouter"].recommended_model.endswith(":free")
    assert not detect_smart_paste("OPENAI_API_KEY=" + "sk-placeholder" + _EXAMPLE_DIGITS[:16])[
        "provider_id"
    ]
    assert (
        detect_smart_paste("https://api.siliconflow.com/v1")["provider_id"] == "siliconflow-global"
    )
    assert detect_smart_paste("https://my-relay.example/v1")["requires_confirmation"]
    assert (
        detect_smart_paste("MODELSCOPE_API_TOKEN=ms-1234567890abcdef1234")["provider_id"]
        == "modelscope"
    )
    assert (
        detect_smart_paste("MOONSHOT_API_KEY=sk-moonshot1234567890abcdef")["provider_id"]
        == "moonshot"
    )
    assert (
        detect_smart_paste("ARK_API_KEY=12345678-1234-4234-9234-1234567890ab")["provider_id"]
        == "volcengine"
    )
    assert (
        detect_smart_paste("GOOGLE_API_KEY=AIzaSyDummyKey1234567890abcd")["provider_id"] == "gemini"
    )
    assert detect_smart_paste("DASHSCOPE_API_KEY=" + _EXAMPLE_HEX_KEY)["provider_id"] == "dashscope"
    assert detect_smart_paste("Bearer sk-" + "g" * 48)["provider_id"] == "siliconflow"
    assert detect_smart_paste("Bearer pk-" + "g" * 48)["provider_id"] == "siliconflow"
    assert (
        detect_smart_paste("Bearer 12345678-1234-4234-9234-1234567890ab")["provider_id"]
        == "volcengine"
    )


@pytest.mark.asyncio
async def test_key_discovery_contacts_the_selected_provider_only(monkeypatch):
    from deeptutor.api.routers.settings_domains import catalog
    from deeptutor.services.settings import provider_probe

    calls = []

    async def probe(binding, url, key, *_args, quick_probe):
        calls.append((binding, url, quick_probe))
        return {"status": "connected", "models": [{"id": "lesson"}]}

    monkeypatch.setattr(provider_probe, "probe_provider", probe)
    key = "sk-example" + _EXAMPLE_DIGITS[:21]

    async def detect(key, hint=None):
        return await catalog.auto_detect_provider_for_key(
            catalog.AutoDetectKeyPayload(api_key=key, hint_provider_id=hint)
        )

    assert (await detect(key))["needs_provider_choice"] and not calls
    assert (await detect(key, "custom"))["needs_provider_choice"] and not calls
    assert (await detect(_EXAMPLE_HEX_KEY))["needs_provider_choice"] and not calls
    assert (await detect(key, "siliconflow-global"))["verified"]
    assert (await detect("sk-" + "g" * 48))["provider_id"] == "siliconflow"
    assert (await detect("sk-" + "g" * 48, "siliconflow-global"))[
        "provider_id"
    ] == "siliconflow-global"
    assert (await detect("pk-" + "g" * 48))["provider_id"] == "siliconflow"
    assert (await detect("pk-" + "g" * 48, "siliconflow-global"))[
        "provider_id"
    ] == "siliconflow-global"
    assert (await detect("AIzaSyDummyKey1234567890abcdefghij"))["provider_id"] == "gemini"
    assert (await detect("gsk_example123456789012345678"))["verified"]
    assert (await detect("ms-example123456789012345678"))["verified"]
    assert (await detect("sk-ant-api03-example" + _EXAMPLE_DIGITS[:15]))[
        "provider_id"
    ] == "anthropic"
    assert (await detect("sk-or-v1-example" + _EXAMPLE_DIGITS[:20]))["provider_id"] == "openrouter"
    assert (await detect("sk-proj-example" + _EXAMPLE_DIGITS[:20]))["provider_id"] == "openai"
    assert (await detect("0123456789abcdef0123456789abcdef.AbCd_Ef-012345"))[
        "provider_id"
    ] == "zhipu"
    assert (await detect("12345678-1234-4234-9234-1234567890ab"))["provider_id"] == "volcengine"
    assert (await detect(_EXAMPLE_HEX_KEY, "deepseek"))["provider_id"] == "deepseek"
    assert (await detect(_EXAMPLE_HEX_KEY, "dashscope"))["provider_id"] == "dashscope"
    assert (await detect("sk-" + "AbCdEfGhIjKlMnOpQrStUvWxYz" + "0123456789" * 2, "moonshot"))[
        "provider_id"
    ] == "moonshot"
    assert [row[1] for row in calls] == [
        "https://api.siliconflow.com/v1",
        "https://api.siliconflow.cn/v1",
        "https://api.siliconflow.com/v1",
        "https://api.siliconflow.cn/v1",
        "https://api.siliconflow.com/v1",
        "https://generativelanguage.googleapis.com/v1beta/openai",
        "https://api.groq.com/openai/v1",
        "https://api-inference.modelscope.cn/v1",
        "https://api.anthropic.com/v1",
        "https://openrouter.ai/api/v1",
        "https://api.openai.com/v1",
        "https://open.bigmodel.cn/api/paas/v4",
        "https://ark.cn-beijing.volces.com/api/v3",
        "https://api.deepseek.com",
        "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "https://api.moonshot.cn/v1",
    ]


@pytest.mark.asyncio
async def test_native_ollama_stream_round_trips_tool_result_and_context(monkeypatch):
    from deeptutor.runtime.agentic.client import LLMClientConfig, build_openai_client

    bodies = []

    async def serve(request):
        assert request.url.path == "/api/chat"
        data = json.loads(request.content)
        bodies.append(data)
        message = {"role": "assistant", "content": ""}
        if len(bodies) == 1:
            message["tool_calls"] = [
                {"function": {"name": "lookup_lesson", "arguments": {"page": 2}}}
            ]
        else:
            message["content"] = "Page two."
        lines = [
            {"message": message, "done": False},
            {
                "message": {"role": "assistant", "content": ""},
                "done": True,
                "done_reason": "stop",
                "eval_count": 1,
            },
        ]
        if data["stream"]:
            return httpx.Response(200, content="\n".join(json.dumps(x) for x in lines).encode())
        return httpx.Response(200, json={"message": message, "done": True})

    original = httpx.AsyncClient

    class client(original):
        def __init__(self, *args, **kwargs):
            if (
                "timeout" in kwargs
                and type(kwargs["timeout"]) is httpx.Timeout
                and "transport" not in kwargs
            ):
                assert kwargs["trust_env"] is False
                kwargs["transport"] = httpx.MockTransport(serve)
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", client)
    cfg = LLMClientConfig(
        binding="ollama",
        model="qwen2.5:0.5b",
        api_key="ollama",
        base_url="http://127.0.0.1:11434/v1",
    )
    conn = build_openai_client(cfg)
    messages = [{"role": "user", "content": "Find page two."}]
    tools = [
        {
            "type": "function",
            "function": {
                "name": "lookup_lesson",
                "description": "Read a page",
                "parameters": {"type": "object", "properties": {"page": {"type": "integer"}}},
            },
        }
    ]
    stream = await conn.chat.completions.create(
        model=cfg.model, messages=messages, tools=tools, stream=True
    )
    chunks = [chunk async for chunk in stream]
    requests = [
        tool
        for chunk in chunks
        for choice in chunk.choices
        for tool in (getattr(choice.delta, "tool_calls", None) or [])
    ]
    tool = next(item for item in requests if getattr(item.function, "name", None))
    messages.extend(
        [
            {
                "role": "assistant",
                "tool_calls": [
                    {
                        "id": tool.id,
                        "type": "function",
                        "function": {"name": tool.function.name, "arguments": '{"page":2}'},
                    }
                ],
            },
            {"role": "tool", "tool_call_id": tool.id, "content": "Page two."},
        ]
    )
    result = await conn.chat.completions.create(
        model=cfg.model, messages=messages, tools=tools, stream=False
    )
    assert result.choices[0].message.content == "Page two."
    assert all(data["options"]["num_ctx"] == 16384 for data in bodies)
    assert bodies[-1]["messages"][-1]["tool_name"] == "lookup_lesson"


@pytest.mark.asyncio
async def test_single_strategy_uses_an_authorized_real_vision_model(monkeypatch):
    from deeptutor.multi_user import model_access
    from deeptutor.services.config import runtime_settings
    from deeptutor.services.model_router import runtime
    from deeptutor.services.model_selection import runtime as selection_runtime

    cfg = SimpleNamespace(
        profile_id="text", model_id="main", binding="openai", model="text", service_name="llm"
    )
    vision = SimpleNamespace(
        profile_id="eyes", model_id="vl", binding="ollama", model="eye", service_name="llm"
    )
    options = [
        {"profile_id": "text", "model_id": "main", "supports_vision": False},
        {"profile_id": "other", "model_id": "vl", "supports_vision": True},
        {"profile_id": "eyes", "model_id": "vl", "supports_vision": True},
    ]
    monkeypatch.setattr(
        runtime, "get_policy", lambda: {"strategy": "single", "models": [], "tasks": {}}
    )
    monkeypatch.setattr(runtime, "_level", lambda: 0)
    monkeypatch.setattr(model_access, "apply_allowed_llm_selection", lambda item: item)
    monkeypatch.setattr(model_access, "allowed_llm_options", lambda: {"options": options})
    monkeypatch.setattr(
        runtime_settings,
        "load_document_parsing_settings",
        lambda: {"image_description_model": {"profile_id": "eyes", "model_id": "vl"}},
    )

    def resolve(selection):
        assert selection == {"profile_id": "eyes", "model_id": "vl"}
        return vision

    monkeypatch.setattr(selection_runtime, "resolve_llm_config_for_selection", resolve)

    async def invoke(item):
        return item.model

    assert await runtime.run_routed(cfg, invoke, require_vision=True) == "eye"
    options[:] = options[:1]
    with pytest.raises(ValueError, match="vision_required"):
        await runtime.run_routed(cfg, invoke, require_vision=True)


@pytest.mark.asyncio
async def test_material_and_practice_grants_checked_before_staging(tmp_path, monkeypatch):
    from deeptutor.api.routers import onboarding
    from deeptutor.multi_user import learning_access
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    permissions = {
        "allowed_surfaces": ["reading", "practice"],
        "reading": {"material_ids": ["workbook"]},
    }
    monkeypatch.setattr(learning_access, "current_learning_policy", lambda: permissions)
    store = SQLiteSessionStore(tmp_path / "session.db")
    monkeypatch.setattr(onboarding, "get_sqlite_session_store", lambda: store)

    def card(material):
        return onboarding.WebAiStageReplyRequest(
            reply_text="Q: Which page?\nA: Page two.", material_id=material
        )

    assert (await onboarding.onboarding_web_ai_stage_reply(card("workbook")))["staged_count"] == 1
    with pytest.raises(PermissionError):
        await onboarding.onboarding_web_ai_stage_reply(card("unassigned"))
    permissions["allowed_surfaces"] = ["reading"]
    with pytest.raises(PermissionError):
        await onboarding.onboarding_web_ai_stage_reply(card("workbook"))


def test_hosted_trial_reservations_are_atomic_and_owner_scoped(tmp_path, monkeypatch):
    from deeptutor.services.onboarding import trial_quota as quota
    from deeptutor.services.onboarding.zero_key_onboarding import get_hosted_trial_public_status

    monkeypatch.delenv("LUCERN_TRIAL_RELAY_KEY", raising=False)
    assert not get_hosted_trial_public_status()["available"]
    monkeypatch.setenv("LUCERN_TRIAL_RELAY_KEY", "ordinary-test-relay")
    monkeypatch.setenv("LUCERN_TRIAL_RELAY_URL", "https://lesson.example/v1")
    monkeypatch.setenv("LUCERN_TRIAL_RELAY_LIMIT", "2")
    cfg = SimpleNamespace(
        profile_id="lucern-hosted-trial",
        api_key="ordinary-test-relay",
        base_url="https://lesson.example/v1",
    )
    first = tmp_path / "first" / "usage.sqlite3"
    monkeypatch.setattr(quota, "ledger_path", lambda: first)

    def reserve(i):
        try:
            quota.reserve_trial_request(cfg)
            return True
        except quota.TrialQuotaExceeded:
            return False

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sum(pool.map(reserve, range(8))) == 2
    assert b"ordinary-test-relay" not in first.read_bytes()
    monkeypatch.setattr(quota, "ledger_path", lambda: tmp_path / "second" / "usage.sqlite3")
    assert reserve(0)


@pytest.mark.asyncio
async def test_hosted_trial_activation_keeps_relay_credentials_server_side(
    tmp_path, monkeypatch, unlocked_test_vault
):
    from deeptutor.api.routers import onboarding
    from deeptutor.api.routers.settings_domains import common
    from deeptutor.services.config.model_catalog import ModelCatalogService
    from deeptutor.services.onboarding.zero_key_onboarding import get_hosted_trial_public_status
    from deeptutor.utils.secret_box import PREFIX

    secret = "ordinary-test-relay"
    service = ModelCatalogService(tmp_path / "model_catalog.json")
    monkeypatch.setattr(common, "get_model_catalog_service", lambda: service)
    monkeypatch.setattr(common, "_require_settings_admin", lambda: None)
    monkeypatch.setenv("LUCERN_TRIAL_RELAY_URL", "https://lesson.example/v1")
    monkeypatch.setenv("LUCERN_TRIAL_RELAY_KEY", secret)
    activated = await onboarding.activate_hosted_trial()
    assert activated["ok"]
    assert secret not in str((activated, get_hosted_trial_public_status()))
    profile = next(
        p for p in service.load()["services"]["llm"]["profiles"] if p["id"] == "lucern-hosted-trial"
    )
    assert profile["api_key"] == secret
    stored = service.path.read_text(encoding="utf8")
    assert secret not in stored and PREFIX in stored


@pytest.mark.asyncio
async def test_sample_cleanup_preserves_a_real_pdf_in_the_same_collection(tmp_path):
    from deeptutor.reading import ReadingCatalogStore, ReadingStore
    from deeptutor.services.practice.sample_packs import install_sample_pack, remove_sample_packs
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    store = ReadingStore(tmp_path / "reading")
    catalog = ReadingCatalogStore(tmp_path / "reading")
    doc = tmp_path / "lesson.pdf"
    with PdfFixture() as pdf:
        page = pdf.add_page()
        page.text((70, 70), "Original course notes")
        pdf.save(doc)
    genuine = store.ingest(doc, filename=doc.name)
    catalog.register_manifest(genuine)
    db = tmp_path / "session.sqlite3"
    SQLiteSessionStore(db)
    installed = await install_sample_pack(
        "stem_math", db_path=db, reading_store=store, catalog=catalog, language="en"
    )
    workspace = installed["workspace_id"]
    catalog.add_material(workspace, genuine.material_id)
    remove_sample_packs(db_path=db, reading_store=store, catalog=catalog)
    record = catalog.get_workspace(workspace)
    assert [tab.material.material_id for tab in record.tabs] == [genuine.material_id]
    assert record.active_material_id == genuine.material_id
    assert "Original course notes" in store.unit_text(genuine.material_id, 1)
