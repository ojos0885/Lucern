"""First-run readiness, provider selection and sample-workbook flashcards."""

from __future__ import annotations

import os
import re
from typing import Any
from urllib.parse import urlparse

from deeptutor.services.local_runtime_probe import LocalModelAdvisor
from deeptutor.services.local_runtime_probe import (
    recommend_local_model_for_hardware as recommend_local_model_for_hardware,
)

from .free_tier_catalog import PROVIDERS

BEGINNER_CLOUD_PROVIDERS = tuple(p.public() for p in PROVIDERS)


ZERO_KEY_CAPABILITIES: tuple[dict[str, str], ...] = (
    {
        "id": "reading_fts5",
        "title_zh": "沉浸式资料精读与全文速查",
        "desc_zh": "流畅批注本地 PDF 与 EPUB，整本教材关键词毫秒定位。",
        "title_en": "Focused Reading & Instant Search",
        "desc_en": "Annotate local PDFs and EPUBs with instant full-text lookup.",
        "href": "/learning/reading/materials",
    },
    {
        "id": "fsrs_sympy",
        "title_zh": "遗忘曲线复习与数学自动判题",
        "desc_zh": "按记忆规律自动安排每日巩固，离线验算公式与推导结果。",
        "title_en": "Smart Review & Offline Math Check",
        "desc_en": "Spaced repetition scheduling paired with offline math verification.",
        "href": "/learning/practice",
    },
    {
        "id": "a4_worksheet",
        "title_zh": "清爽 A4 错题卷与手写留档",
        "desc_zh": "一键排版打印纸质自测卷，随手拍下草稿与笔记统一归档。",
        "title_en": "Printable A4 Drills & Paper Notes",
        "desc_en": "Export clean A4 worksheets and archive handwritten scratch work.",
        "href": "/learning/practice",
    },
    {
        "id": "formula_and_retraction",
        "title_zh": "复杂公式清晰还原与文献核验",
        "desc_zh": "修复乱码断行版面，离线核查学术引文与论文撤稿状态。",
        "title_en": "Formula Clarity & Citation Checks",
        "desc_en": "Clean up broken PDF formulas and verify academic citations offline.",
        "href": "/co-writer",
    },
)


def _mask_secret(secret: str) -> str:
    s = (secret or "").strip()
    if len(s) <= 8:
        return "****" if s else ""
    return f"{s[:4]}****{s[-4:]}"


def detect_smart_paste(raw_text: str) -> dict[str, Any]:
    """Lane 3: Extract API key, optional base URL, and provider guess from messy user paste.

    Handles raw keys, `.env` assignments (`OPENAI_API_KEY=...`, `DEEPSEEK_API_KEY=...`),
    and copied `curl -H "Authorization: Bearer ..."` snippets. Never returns raw secret in logs;
    returns extracted key strictly in the direct API response for immediate client-side form fill
    plus a masked preview.
    """
    text = (raw_text or "").strip()
    if not text:
        return {
            "detected": False,
            "provider_id": "",
            "confidence": "none",
            "extracted_key": "",
            "masked_key": "",
            "base_url": "",
            "recommended_model": "",
            "hint_zh": "请直接粘贴复制到的 API Key、.env 文本或 curl 示例。",
            "hint_en": "Paste an API key, .env line, or curl snippet.",
        }

    # Extract explicit URL cleanly (Codex v19 #03: support dual-stack bracketed IPv6 loopback like
    # `http://[::1]:11434/v1` via structured `urlparse` + `ipaddress` validation).
    import ipaddress

    url_source = re.sub(r"(?<=[^\s=])([A-Z][A-Z0-9_]{2,}=)", r" \1", text)
    m_url = re.search(
        r"https?://(?:\[[0-9A-Fa-f:]+\]|[A-Za-z0-9._-]+)(?::\d{1,5})?(?:/[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]*)?",
        url_source,
    )
    pasted_url = ""
    if m_url:
        cand_url = m_url.group(0).rstrip("/.,;\"'")
        try:
            parsed_u = urlparse(cand_url)
            _ = parsed_u.port
            host = (parsed_u.hostname or "").lower()
        except ValueError:
            parsed_u = None
            host = ""
        is_valid_ip = False
        if host:
            try:
                ipaddress.ip_address(host)
                is_valid_ip = True
            except ValueError:
                is_valid_ip = False
        if (
            parsed_u is not None
            and parsed_u.scheme in {"http", "https"}
            and parsed_u.netloc
            and (host == "localhost" or "." in host or is_valid_ip)
        ):
            pasted_url = cand_url

    # Try extracting key from Bearer / env assignment / known key token formats
    extracted = ""
    for pat in (
        r"(?:Authorization\s*:\s*Bearer|Bearer)\s+([A-Za-z0-9_.-]{16,180})",
        r"(?:API_KEY|TOKEN)\s*=\s*['\"]?([A-Za-z0-9_.-]{16,180})['\"]?",
        r"\b(AIza[0-9A-Za-z_-]{20,80})\b",
        r"\b(sk-or-v1-[0-9A-Za-z_-]{20,120})\b",
        r"\b(ms-[0-9A-Za-z_-]{16,160})\b",
        r"\b(gsk_[0-9A-Za-z_-]{16,120})\b",
        r"\b(sk-ant-[0-9A-Za-z_-]{20,150})\b",
        r"\b(sk-(?:proj|svcacct|admin)-[0-9A-Za-z_-]{20,180})\b",
        r"\b([0-9a-fA-F]{24,48}\.[0-9A-Za-z_-]{8,64})\b",
        r"\b([0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12})\b",
        r"\b((?:sk|pk)-[0-9A-Za-z_-]{16,160})\b",
    ):
        m = re.search(pat, text)
        if m:
            extracted = m.group(1).strip()
            break
    # Codex M02 + R16-LOW-01: Never treat a bare http(s):// URL (e.g. `http://localhost:11434/v1`
    # or `https://relay.example.com/v1/chat/completions`) as an API key!
    if (
        not extracted
        and not pasted_url
        and not re.match(r"^https?://", text, re.IGNORECASE)
        and " " not in text
        and "\n" not in text
        and len(text) >= 16
    ):
        extracted = text

    # R12-MED-03: Normalize user-pasted URL BEFORE matching so custom proxy `curl .../v1/chat/completions`
    # keeps its exact custom base URL instead of silently overwriting with SiliconFlow!
    cleaned_pasted_url = re.sub(
        r"/(?:chat/completions|responses|embeddings)/?$",
        "",
        pasted_url.strip().rstrip("/"),
        flags=re.IGNORECASE,
    )
    provider_id = ""
    confidence = "low"

    # A pasted origin determines whether the credential is eligible for a provider preset.
    # Custom endpoints stay in the manual form and never enter credential discovery.
    from .free_tier_catalog import BY_ID

    host = urlparse(cleaned_pasted_url).hostname if cleaned_pasted_url else ""
    official_hosts = {urlparse(p.base_url).hostname: p.id for p in BY_ID.values()}
    official_hosts.update(
        {
            "api.openai.com": "openai",
            "api.anthropic.com": "anthropic",
            "api.moonshot.cn": "moonshot",
            "api.moonshot.ai": "moonshot",
            "ark.cn-beijing.volces.com": "volcengine",
        }
    )
    if host:
        provider_id = official_hosts.get(host, "custom")
        confidence = "high"
    else:
        env_providers = {
            "SILICONFLOW_GLOBAL_API_KEY": "siliconflow-global",
            "SILICONFLOW_API_KEY": "siliconflow",
            "ZHIPU_API_KEY": "zhipu",
            "ZHIPUAI_API_KEY": "zhipu",
            "BIGMODEL_API_KEY": "zhipu",
            "DASHSCOPE_API_KEY": "dashscope",
            "QWEN_API_KEY": "dashscope",
            "DEEPSEEK_API_KEY": "deepseek",
            "GROQ_API_KEY": "groq",
            "MODELSCOPE_API_TOKEN": "modelscope",
            "MODELSCOPE_API_KEY": "modelscope",
            "GEMINI_API_KEY": "gemini",
            "GOOGLE_API_KEY": "gemini",
            "OPENROUTER_API_KEY": "openrouter",
            "ANTHROPIC_API_KEY": "anthropic",
            "CLAUDE_API_KEY": "anthropic",
            "MOONSHOT_API_KEY": "moonshot",
            "KIMI_API_KEY": "moonshot",
            "ARK_API_KEY": "volcengine",
            "VOLCENGINE_API_KEY": "volcengine",
        }
        env = re.search(r"(?im)^\s*(?:export\s+)?([A-Z][A-Z0-9_]+)\s*=", text)
        provider_id = env_providers.get(env.group(1).upper(), "") if env else ""
        if not provider_id:
            prefixes = (
                ("gsk_", "groq"),
                ("ms-", "modelscope"),
                ("AIza", "gemini"),
                ("sk-or-v1-", "openrouter"),
                ("sk-ant-", "anthropic"),
                ("sk-proj-", "openai"),
                ("sk-svcacct-", "openai"),
                ("sk-admin-", "openai"),
            )
            provider_id = next((p for prefix, p in prefixes if extracted.startswith(prefix)), "")
        if not provider_id and re.fullmatch(r"(?:sk|pk)-(?=[a-z]*[g-z])[a-z]{48}", extracted):
            provider_id = "siliconflow"
        if not provider_id and re.fullmatch(r"[0-9a-fA-F]{24,48}\.[0-9A-Za-z_-]{8,64}", extracted):
            provider_id = "zhipu"
        if not provider_id and re.fullmatch(
            r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", extracted
        ):
            provider_id = "volcengine"
        confidence = "high" if provider_id else "low"

    _extra_provider_defaults = {
        "openai": ("https://api.openai.com/v1", "gpt-6.2-sol"),
        "anthropic": ("https://api.anthropic.com/v1", "claude-sonnet-5-5"),
        "moonshot": ("https://api.moonshot.cn/v1", "kimi-k3.1-pro-highspeed"),
        "volcengine": ("https://ark.cn-beijing.volces.com/api/v3", "doubao-seed-evolving"),
    }
    provider_meta = next((p for p in BEGINNER_CLOUD_PROVIDERS if p["id"] == provider_id), None)
    extra_base, extra_model = _extra_provider_defaults.get(provider_id, ("", ""))
    base_url = cleaned_pasted_url or (
        provider_meta["base_url"] if provider_meta else extra_base
    )
    rec_model = (
        provider_meta["recommended_model"] if provider_meta else extra_model
    )

    if not extracted:
        url_only = bool(base_url)
        if url_only:
            from urllib.parse import urlsplit

            parsed_host = (urlsplit(base_url).hostname or "").strip().lower()
            is_local_url = parsed_host in {"localhost", "127.0.0.1", "::1"}
            hint_zh = (
                f"已识别本机接口地址（{base_url}），未检测到 API Key（本机 Ollama/LM Studio 通常可留空密钥，只需确认模型名称）。"
                if is_local_url
                else f"已识别接口地址（{base_url}），但未检测到 API Key；请继续粘贴你的密钥（如 `sk-...`）并确认模型名称。"
            )
            hint_en = (
                f"Detected local endpoint URL ({base_url}) without an API key (local Ollama/LM Studio can leave the key blank; confirm the model name)."
                if is_local_url
                else f"Detected endpoint URL ({base_url}) without an API key; please paste your API key (e.g. `sk-...`) and confirm the model name."
            )
        else:
            hint_zh = "未在粘贴内容中找到有效密钥，请确认是否完整复制了 `sk-...` 或 `AIza...`。"
            hint_en = "No valid API key found in pasted text. Please verify you copied the full key."
        return {
            "detected": False,
            "url_only_detected": url_only,
            "provider_id": provider_id,
            "confidence": "url_only" if url_only else "none",
            "requires_confirmation": provider_id in {"", "custom"},
            "extracted_key": "",
            "masked_key": "",
            "base_url": base_url,
            "recommended_model": rec_model,
            "hint_zh": hint_zh,
            "hint_en": hint_en,
        }

    if provider_id == "custom" or not rec_model:
        hint_zh = (
            f"已识别自定义中转接口（{base_url}）与密钥（{_mask_secret(extracted)}）；请填写或确认该中转站支持的模型名称后点击测试启用。"
            if base_url
            else f"已提取密钥（{_mask_secret(extracted)}）；请确认上方接口地址与模型名称后点击测试启用。"
        )
        hint_en = (
            f"Detected custom relay ({base_url}) and key ({_mask_secret(extracted)}); please confirm your relay's model name before clicking Save & Test."
            if base_url
            else f"Extracted key ({_mask_secret(extracted)}); confirm base URL and model name before clicking Save & Test."
        )
    else:
        hint_zh = (
            f"已识别密钥（{_mask_secret(extracted)}）并自动匹配「{provider_id}」与推荐模型 `{rec_model}`，直接点击测试启用即可。"
            if confidence == "high"
            else f"已提取密钥（{_mask_secret(extracted)}），请选择签发此密钥的厂商。"
        )
        hint_en = (
            f"Detected key ({_mask_secret(extracted)}) and matched `{provider_id}` with `{rec_model}` — click Save & Test."
            if confidence == "high"
            else f"Extracted key ({_mask_secret(extracted)}). Select the provider that issued this key."
        )
    return {
        "detected": True,
        "url_only_detected": False,
        "provider_id": provider_id,
        "confidence": confidence,
        "requires_confirmation": provider_id in {"", "custom"},
        "extracted_key": extracted,
        "masked_key": _mask_secret(extracted),
        "base_url": base_url,
        "recommended_model": rec_model,
        "hint_zh": hint_zh,
        "hint_en": hint_en,
    }


def translate_connection_error(
    status_code: int | None,
    raw_error: str,
    *,
    language: str = "zh",
) -> dict[str, str]:
    """Lane 3: Convert cryptic HTTP/TLS/JSON errors into calm beginner-friendly action steps."""
    zh = not str(language or "zh").lower().startswith("en")
    err_l = (raw_error or "").lower()
    code = int(status_code) if status_code is not None else 0

    if code == 401 or "invalid api key" in err_l or "incorrect api key" in err_l or "unauthorized" in err_l:
        return {
            "category": "auth",
            "title": "密钥不正确或少复制了字符" if zh else "API key was rejected",
            "action": (
                "请检查是否多复制了空格或漏掉开头 `sk-`，并确认选中的厂商卡片与密钥来源一致。"
                if zh
                else "Check for missing characters or extra spaces, and verify the selected provider matches this key."
            ),
        }
    if code == 402 or "insufficient" in err_l or "balance" in err_l or "quota" in err_l or "billing" in err_l:
        return {
            "category": "quota",
            "title": "该账号余额不足或免费额度已用完" if zh else "Insufficient balance or free quota exhausted",
            "action": (
                "可前往厂商控制台充值（请先核对厂商价格），或切换到「智谱 glm-4.7-flash / 本机 Ollama」零成本继续学习。"
                if zh
                else "Top up credits on the provider portal, or switch to a free tier / local Ollama model."
            ),
        }
    if code == 403 or "region" in err_l or "country" in err_l or "forbidden" in err_l:
        return {
            "category": "region",
            "title": "当前网络地区无法直连该海外厂商" if zh else "Region or permission restriction",
            "action": (
                "建议直接切换「硅基流动 / 智谱 / 通义千问 / DeepSeek」国内直连厂商。"
                if zh
                else "Switch to a direct-access provider or verify API key permissions."
            ),
        }
    if code == 429 or "rate limit" in err_l:
        return {
            "category": "rate_limit",
            "title": "请求过于频繁（触发平台限流）" if zh else "Rate limit reached",
            "action": (
                "请等待 10–30 秒后重试；复习与数学判题可优先使用本地免费离线模式不受限流影响。"
                if zh
                else "Wait 10–30 seconds and retry; offline FSRS & SymPy grading work without limits."
            ),
        }
    if "timeout" in err_l or "timed out" in err_l or "connect" in err_l or "dns" in err_l or "ssl" in err_l:
        return {
            "category": "network",
            "title": "网络连接超时或无法访问接口地址" if zh else "Network timeout or unreachable endpoint",
            "action": (
                "若为海外厂商（OpenAI/Gemini）请检查网络代理，或改用国内直连厂商。"
                if zh
                else "Check network connectivity/proxy, or switch to a local Ollama model."
            ),
        }
    return {
        "category": "unknown",
        "title": "连接未通过，请稍后重试" if zh else "Connection test failed",
        "action": (
            "可先打开样书继续学习，再到设置中检查模型。"
            if zh
            else "Open a sample book to continue learning, then check the model in Settings."
        ),
    }


def parse_web_ai_reply_with_meta(
    reply_text: str,
    *,
    source_title: str = "",
    page: int | str | None = None,
    limit: int = 12,
) -> dict[str, Any]:
    """Lane 4 (Codex v19 #02): Parse BOTH `Q:/A:` (`问:/答:`) AND inline `Question :: Answer`
    flashcards from a single mixed Web-AI reply in source-line order, deduplicating by question
    and reporting any non-empty unparsed lines explicitly."""
    text = (reply_text or "").strip()
    if not text:
        return {"cards": [], "unparsed_lines": [], "unparsed_count": 0}
    citation = ""
    if source_title.strip():
        citation = f"{source_title.strip()} p.{page}" if page not in (None, "") else source_title.strip()

    # Build character offset map per line so Pattern 1 & Pattern 2 merge in exact source order
    lines = text.splitlines(keepends=True)
    line_ranges: list[tuple[int, int, str]] = []
    offset = 0
    for raw_ln in lines:
        line_ranges.append((offset, offset + len(raw_ln), raw_ln.rstrip("\r\n")))
        offset += len(raw_ln)

    # Identify fenced code blocks so neither pattern parses code snippets (e.g. C++ `std::`)
    fenced_line_idxs: set[int] = set()
    in_fence = False
    for idx, (_s, _e, ln_txt) in enumerate(line_ranges):
        s_line = ln_txt.strip()
        if s_line.startswith("```") or s_line.startswith("~~~"):
            fenced_line_idxs.add(idx)
            in_fence = not in_fence
            continue
        if in_fence:
            fenced_line_idxs.add(idx)

    # Build a masked copy replacing fenced lines with spaces of identical length so offsets stay exact
    masked_text = "".join(
        (" " * len(raw_ln.rstrip("\r\n")) + ("\n" if raw_ln.endswith("\n") else ""))
        if idx in fenced_line_idxs
        else raw_ln
        for idx, raw_ln in enumerate(lines)
    )

    candidates: list[tuple[int, dict[str, Any]]] = []
    consumed_spans: list[tuple[int, int]] = []

    # Pattern 1: Q: ... \n A: ... (supports Q1:/问:/问题:/答:/答案:/Markdown bold)
    qa_re = re.compile(
        r"(?:^|\n)\s*(?:\*\*|__)?(?:Q\d*|问题|问)\s*[:：]\s*(?:\*\*|__)?\s*(.+?)\s*\n+"
        r"\s*(?:\*\*|__)?(?:A\d*|答案|答)\s*[:：]\s*(?:\*\*|__)?\s*(.+?)"
        r"(?=\n\s*(?:\*\*|__)?(?:Q\d*|问题|问)\s*[:：]|\n\s*[^\n]*(?:\s::\s|：：)|\n\s*\n|\Z)",
        re.S | re.I,
    )
    for m in qa_re.finditer(masked_text):
        q = re.sub(r"\s+", " ", m.group(1)).strip(" *-")
        a = re.sub(r"\s+", " ", m.group(2)).strip(" *-")
        if len(q) >= 4 and len(a) >= 1:
            candidates.append((m.start(), {"question": q[:500], "answer": a[:1200], "citation": citation}))
            consumed_spans.append((m.start(), m.end()))

    def _span_consumed(s_pos: int, e_pos: int) -> bool:
        return any(not (e_pos <= cs or s_pos >= ce) for cs, ce in consumed_spans)

    # Pattern 2: Inline `Question :: Answer` / `问题：：答案` lines (ALWAYS runs alongside Pattern 1!)
    unparsed_lines: list[str] = []
    for idx, (l_start, l_end, ln_txt) in enumerate(line_ranges):
        if idx in fenced_line_idxs:
            continue
        s_line = ln_txt.strip()
        if not s_line or _span_consumed(l_start, l_end):
            continue
        if " :: " in s_line or "：：" in s_line:
            sep = " :: " if " :: " in s_line else "：："
            left, right = s_line.split(sep, 1)
            q = left.strip(" -*0123456789.)")
            a = right.strip()
            if len(q) >= 4 and len(a) >= 1:
                candidates.append((l_start, {"question": q[:500], "answer": a[:1200], "citation": citation}))
                consumed_spans.append((l_start, l_end))
                continue
        unparsed_lines.append(s_line[:200])

    # Merge in exact source-line order & deduplicate by normalized question
    candidates.sort(key=lambda item: item[0])
    cards: list[dict[str, Any]] = []
    seen_q: set[str] = set()
    for _pos, card in candidates:
        q_key = card["question"].casefold()
        if q_key in seen_q:
            continue
        seen_q.add(q_key)
        cards.append(card)
        if len(cards) >= limit:
            break

    return {
        "cards": cards,
        "unparsed_lines": unparsed_lines[:20],
        "unparsed_count": len(unparsed_lines),
    }


def parse_web_ai_reply_to_cards(
    reply_text: str,
    *,
    source_title: str = "",
    page: int | str | None = None,
    limit: int = 12,
) -> list[dict[str, Any]]:
    """Lane 4: Deterministically parse Q:/A: or 问:/答: and `::` flashcards from a pasted Web-AI reply."""
    return parse_web_ai_reply_with_meta(
        reply_text,
        source_title=source_title,
        page=page,
        limit=limit,
    )["cards"]


def get_hosted_trial_config() -> dict[str, Any] | None:
    """Server-side pluggable hosted trial relay slot (env-configured, never hardcoded).

    Operators deploying Lucern with a rate-limited free trial relay set:
    - ``LUCERN_TRIAL_RELAY_URL`` (OpenAI-compatible or Anthropic-compatible endpoint)
    - ``LUCERN_TRIAL_RELAY_KEY`` (server-side relay credential; never sent to browser)
    Optional:
    - ``LUCERN_TRIAL_RELAY_MODEL`` (default ``deepseek-ai/DeepSeek-V4.1-Flash``)
    - ``LUCERN_TRIAL_RELAY_BINDING`` (default ``openai``)
    - ``LUCERN_TRIAL_RELAY_LIMIT`` (default ``20``)
    - ``LUCERN_TRIAL_RELAY_LABEL`` (default ``Lucern Trial``)
    """
    relay_url = (os.environ.get("LUCERN_TRIAL_RELAY_URL") or "").strip().rstrip("/")
    relay_key = (os.environ.get("LUCERN_TRIAL_RELAY_KEY") or "").strip()
    if not relay_url or not relay_key:
        return None
    model = (os.environ.get("LUCERN_TRIAL_RELAY_MODEL") or "deepseek-ai/DeepSeek-V4.1-Flash").strip()
    binding = (os.environ.get("LUCERN_TRIAL_RELAY_BINDING") or "openai").strip().lower() or "openai"
    label = (os.environ.get("LUCERN_TRIAL_RELAY_LABEL") or "Lucern Trial").strip()
    raw_limit = (os.environ.get("LUCERN_TRIAL_RELAY_LIMIT") or "20").strip()
    try:
        quota_limit = max(1, min(500, int(raw_limit)))
    except ValueError:
        quota_limit = 20
    return {
        "base_url": relay_url,
        "api_key": relay_key,
        "model": model,
        "binding": binding,
        "label": label,
        "quota_limit": quota_limit,
    }


def get_hosted_trial_public_status() -> dict[str, Any]:
    """Public metadata for the optional hosted trial relay (never exposes credentials)."""
    cfg = get_hosted_trial_config()
    if not cfg:
        return {
            "available": False,
            "quota_limit": 0,
            "model_label": "",
            "provider_label": "",
        }
    model_id = str(cfg["model"])
    model_label = model_id.split("/")[-1] if "/" in model_id else model_id
    return {
        "available": True,
        "quota_limit": int(cfg["quota_limit"]),
        "model_label": model_label,
        "provider_label": str(cfg["label"]),
    }


def get_zero_key_readiness(*, llm_configured: bool = False, probe_local: bool = False) -> dict[str, Any]:
    """Describe the model setup and offline learning options available to this account."""
    local_info = LocalModelAdvisor().first_run(probe=probe_local)
    hosted_trial = get_hosted_trial_public_status()
    return {
        "llm_configured": bool(llm_configured),
        "zero_key_ready": True,
        "hosted_trial": hosted_trial,
        "lanes": [
            {"id": "zero_key_sample", "requires_api_key": False, "ready_now": True},
            {
                "id": "local_free_ai",
                "requires_api_key": False,
                "ready_now": bool(local_info["ready_for_one_click"]),
            },
            {
                "id": "cloud_beginner_wizard",
                "requires_api_key": True,
                "requires_provider_choice": True,
            },
        ],
        "zero_key_capabilities": list(ZERO_KEY_CAPABILITIES),
        "sample_packs": ["exam_cert", "stem_math", "humanities_reading"],
        "local_ai": local_info,
        "beginner_cloud_providers": list(BEGINNER_CLOUD_PROVIDERS),
    }
