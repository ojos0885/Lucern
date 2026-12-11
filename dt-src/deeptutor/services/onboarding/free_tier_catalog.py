"""Official provider destinations used by first-run discovery and model selection."""

from dataclasses import dataclass
from typing import Literal

_OFFICIAL_REFERENCES = {
    "zhipu": (
        "https://docs.bigmodel.cn/cn/guide/start/pricing",
        "https://docs.bigmodel.cn/cn/guide/start/pricing",
    ),
    "siliconflow": (
        "https://docs.siliconflow.cn/cn/userguide/introduction",
        "https://cloud.siliconflow.cn/open/models?types=chat",
    ),
    "dashscope": (
        "https://help.aliyun.com/zh/model-studio/new-free-quota",
        "https://help.aliyun.com/zh/model-studio/models",
    ),
    "modelscope": (
        "https://modelscope.cn/docs/model-service/API-Inference/intro",
        "https://modelscope.cn/models/Qwen/Qwen3-8B",
    ),
    "gemini": (
        "https://ai.google.dev/gemini-api/docs/pricing",
        "https://ai.google.dev/gemini-api/docs/models/gemini-3.1-flash-lite",
    ),
    "groq": (
        "https://console.groq.com/docs/rate-limits",
        "https://console.groq.com/docs/model/llama-3.1-8b-instant",
    ),
    "openrouter": (
        "https://openrouter.ai/docs/api/reference/limits",
        "https://openrouter.ai/nvidia/nemotron-3-ultra-550b-a55b:free",
    ),
    "siliconflow-global": (
        "https://docs.siliconflow.com/en/userguide/introduction",
        "https://cloud.siliconflow.com/models",
    ),
    "deepseek": (
        "https://api-docs.deepseek.com/quick_start/pricing",
        "https://api-docs.deepseek.com/quick_start/pricing",
    ),
}


@dataclass(frozen=True)
class Provider:
    id: str
    name_zh: str
    name_en: str
    region: Literal["domestic", "international"]
    tier_kind: Literal["permanent_free_model", "starter_credits", "low_cost_paid"]
    binding: str
    base_url: str
    recommended_model: str
    portal_url: str
    requires_credit_card: bool = False
    oauth_pkce_supported: bool = False
    quota_summary_zh: str = ""
    quota_summary_en: str = ""
    setup_minutes: int = 2
    channel_priority: int = 50

    def public(self) -> dict:
        labels = {
            "permanent_free_model": (
                "免费模型",
                "Free model",
                "可使用厂商免费层，受账号和速率配额限制。",
                "Free-tier access is subject to the provider’s account and rate limits.",
            ),
            "starter_credits": (
                "入门额度",
                "Starter allowance",
                "体验额度按厂商现行政策向符合条件的账号发放。请在控制台确认可用余额、到期时间与后续计费。",
                "Starter allowances depend on account eligibility and provider policy. Check the balance, expiry and billing in your account.",
            ),
            "low_cost_paid": (
                "按量付费",
                "Pay as you go",
                "按模型用量计费。",
                "Usage is billed at the model’s published rates.",
            ),
        }
        zh, en, detail_zh, detail_en = labels[self.tier_kind]
        pricing_url, model_url = _OFFICIAL_REFERENCES[self.id]
        return {
            **vars(self),
            "pricing_url": pricing_url,
            "model_url": model_url,
            "sources_verified_on": "2026-11-26",
            "cn_direct": self.region == "domestic",
            "free_tier": self.tier_kind != "low_cost_paid",
            "badge_zh": zh,
            "badge_en": en,
            "cost_hint_zh": detail_zh,
            "cost_hint_en": detail_en,
        }


PROVIDERS = (
    Provider(
        "zhipu",
        "智谱",
        "Zhipu BigModel",
        "domestic",
        "permanent_free_model",
        "zhipu",
        "https://open.bigmodel.cn/api/paas/v4",
        "glm-4.7-flash",
        "https://open.bigmodel.cn/usercenter/proj-mgmt/apikeys",
        requires_credit_card=False,
        oauth_pkce_supported=False,
        quota_summary_zh="GLM-4.7-Flash 免费调用（受账号与速率配额限制，无需信用卡）",
        quota_summary_en="Free GLM-4.7-Flash tier (account & rate limits apply, no card required)",
        setup_minutes=2,
        channel_priority=10,
    ),
    Provider(
        "siliconflow",
        "硅基流动中国站",
        "SiliconFlow China",
        "domestic",
        "starter_credits",
        "siliconflow",
        "https://api.siliconflow.cn/v1",
        "deepseek-ai/DeepSeek-V4.1-Flash",
        "https://cloud.siliconflow.cn/account/ak",
        requires_credit_card=False,
        oauth_pkce_supported=False,
        quota_summary_zh="新账号获赠入门额度，部分开源小模型长期免费",
        quota_summary_en="Starter credits on signup plus select free open-weights models",
        setup_minutes=2,
        channel_priority=40,
    ),
    Provider(
        "dashscope",
        "阿里云百炼",
        "Alibaba Cloud Model Studio",
        "domestic",
        "starter_credits",
        "dashscope",
        "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "qwen3.5-plus",
        "https://bailian.console.aliyun.com/?apiKey=1",
        requires_credit_card=False,
        oauth_pkce_supported=False,
        quota_summary_zh="新开通百炼账号享免费体验额度（以控制台显示为准）",
        quota_summary_en="Starter free token allowance for new Model Studio accounts",
        setup_minutes=2,
        channel_priority=30,
    ),
    Provider(
        "modelscope",
        "魔搭社区",
        "ModelScope",
        "domestic",
        "starter_credits",
        "modelscope",
        "https://api-inference.modelscope.cn/v1",
        "Qwen/Qwen3-8B",
        "https://modelscope.cn/my/myaccesstoken",
        requires_credit_card=False,
        oauth_pkce_supported=False,
        quota_summary_zh="每日约 2,000 次免费 API 推理额度，适合轻量答疑与制卡",
        quota_summary_en="~2,000 free daily inference calls for lightweight Q&A & cards",
        setup_minutes=2,
        channel_priority=20,
    ),
    Provider(
        "gemini",
        "Google AI Studio",
        "Google AI Studio",
        "international",
        "permanent_free_model",
        "gemini",
        "https://generativelanguage.googleapis.com/v1beta/openai",
        "gemini-3.1-flash-lite",
        "https://aistudio.google.com/apikey",
        requires_credit_card=False,
        oauth_pkce_supported=False,
        quota_summary_zh="Google AI Studio 免费层级（受 RPM/RPD 限制，需海外网络）",
        quota_summary_en="Google AI Studio free tier with RPM/RPD limits, no card needed",
        setup_minutes=2,
        channel_priority=25,
    ),
    Provider(
        "groq",
        "Groq",
        "Groq",
        "international",
        "permanent_free_model",
        "groq",
        "https://api.groq.com/openai/v1",
        "llama-3.1-8b-instant",
        "https://console.groq.com/keys",
        requires_credit_card=False,
        oauth_pkce_supported=False,
        quota_summary_zh="极速免费 LPU 层（受每分钟/每日 Token 与请求数限流）",
        quota_summary_en="Fast LPU free tier with per-minute and daily token/request caps",
        setup_minutes=2,
        channel_priority=35,
    ),
    Provider(
        "openrouter",
        "OpenRouter",
        "OpenRouter",
        "international",
        "permanent_free_model",
        "openrouter",
        "https://openrouter.ai/api/v1",
        "nvidia/nemotron-3-ultra-550b-a55b:free",
        "https://openrouter.ai/settings/keys",
        requires_credit_card=False,
        oauth_pkce_supported=True,
        quota_summary_zh="支持浏览器一键登录，:free 免费模型约 50 次/日，无需信用卡",
        quota_summary_en="One-click OAuth PKCE; ~50 req/day on :free models, no card required",
        setup_minutes=1,
        channel_priority=15,
    ),
    Provider(
        "siliconflow-global",
        "硅基流动国际站",
        "SiliconFlow Global",
        "international",
        "starter_credits",
        "siliconflow",
        "https://api.siliconflow.com/v1",
        "deepseek-ai/DeepSeek-V4.1-Flash",
        "https://cloud.siliconflow.com/account/ak",
        requires_credit_card=False,
        oauth_pkce_supported=False,
        quota_summary_zh="国际站新账号获赠入门体验额度（需海外网络）",
        quota_summary_en="Global starter credits for new accounts",
        setup_minutes=2,
        channel_priority=50,
    ),
    Provider(
        "deepseek",
        "DeepSeek",
        "DeepSeek",
        "domestic",
        "low_cost_paid",
        "deepseek",
        "https://api.deepseek.com",
        "deepseek-flash",
        "https://platform.deepseek.com/api_keys",
        requires_credit_card=False,
        oauth_pkce_supported=False,
        quota_summary_zh="低价按量计费（支持微信/支付宝充值，无常驻免费额度）",
        quota_summary_en="Low-cost pay-as-you-go billing (no permanent free tier)",
        setup_minutes=2,
        channel_priority=80,
    ),
)

BY_ID = {p.id: p for p in PROVIDERS}
