"""Background warm-up for the local knowledge-base stack.

Why this exists
---------------
The API process keeps cold start minimal by deferring retrieval metadata and
optional HTTP reranker readiness checks to a background thread so `/starting`
can report progress immediately while local vector/FTS5 pools are verified.

Disable with ``DEEPTUTOR_WARMUP=0``.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import socket
import threading
import time
from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import HTMLResponse

from deeptutor.api.contracts.responses import health as health_responses
from deeptutor.api.routers.auth import require_admin

logger = logging.getLogger(__name__)

router = APIRouter()

FRONTEND_HOST = os.environ.get("DEEPTUTOR_FRONTEND_HOST", "127.0.0.1")
FRONTEND_PORT = int(
    os.environ.get("DEEPTUTOR_FRONTEND_PORT") or os.environ.get("FRONTEND_PORT", "3782")
)


# DEEPTUTOR_PATCH: warmup_failure_state
def search_problem(result: Any, stages: list[dict[str, Any]] | None = None) -> str:
    """Explain why a warm-up search came back degraded ("" when it looks fine).

    ``RAGService.search`` never raises for stack problems: with the local
    embedding service down it returns ``{"answer": "The bound embedding model
    configuration changed...", "content": "", "error_type":
    "embedding_binding_unavailable"}``.  Only checking exceptions is what made
    warm-up report 就绪 and then fail on the user's first question.
    """
    if not isinstance(result, dict):
        return "检索返回了无法识别的结果"
    kind = str(result.get("error_type") or "").strip()
    if kind:
        detail = str(result.get("answer") or "").strip()[:160]
        return f"{kind}: {detail}" if detail else kind
    if result.get("needs_reindex"):
        return str(result.get("answer") or "当前嵌入模型需要重新建立索引")[:160]
    content = result.get("content")
    if isinstance(content, str) and not content.strip():
        # The generic warm-up word need not occur in a healthy textbook. Only
        # accept an empty answer if real candidates reached the final ranker.
        if stages and any(stage["stage"] == "fusion" and stage["count"] for stage in stages):
            if any(stage["stage"] == "rerank" and stage["status"] == "no_match" for stage in stages):
                return ""
        return "检索结果为空"
    return ""


_LOCK = threading.Lock()
_STATE: dict[str, Any] = {
    "status": "idle",  # idle | running | ready | skipped | error
    "stage": "",
    "kb": "",
    "progress": 0,
    "started_at": None,
    "finished_at": None,
    "seconds": None,
    "search_seconds": None,
    "warmed": [],
    # DEEPTUTOR_PATCH: warmup_failure_state
    # Per-KB failures, so the splash page can explain *why* it is not ready.
    "failures": [],
    "error": "",
    "fast_accel": None,
}
_THREAD: threading.Thread | None = None


def _update(**kwargs: Any) -> None:
    with _LOCK:
        _STATE.update(kwargs)


def get_state() -> dict[str, Any]:
    with _LOCK:
        snapshot = dict(_STATE)
        snapshot["warmed"] = list(_STATE.get("warmed") or [])
        snapshot["failures"] = list(
            _STATE.get("failures") or []
        )  # DEEPTUTOR_PATCH: warmup_failure_state
    snapshot["frontend_ready"] = _frontend_up()
    return snapshot


def _frontend_up() -> bool:
    try:
        with socket.create_connection((FRONTEND_HOST, FRONTEND_PORT), timeout=0.2):
            return True
    except OSError:
        return False


def _kb_candidates() -> list[tuple[str, dict]]:
    """Local knowledge bases with usable metadata."""
    try:
        from deeptutor.services.path_service import get_path_service

        root = Path(get_path_service().get_knowledge_bases_root())
        config = json.loads((root / "kb_config.json").read_text(encoding="utf-8"))
    except Exception:
        logger.debug("warm-up: no knowledge-base config found", exc_info=True)
        return []

    entries = config.get("knowledge_bases") or {}
    defaults = config.get("defaults") or {}

    preferred = None
    for key in ("default_kb", "default_knowledge_base", "default"):
        value = defaults.get(key)
        if isinstance(value, str) and value:
            preferred = value
            break

    usable: list[str] = []
    for name, meta in entries.items():
        if not isinstance(meta, dict):
            continue
        if meta.get("rag_provider") not in (None, "llamaindex", "native"):
            continue  # pageindex / graphrag are remote; warming them is a no-op
        if meta.get("status") not in (None, "ready"):
            continue
        usable.append(name)

    # Metadata checks do not load the index.
    usable.sort(key=lambda name: (name != preferred, name))
    return [(name, entries[name]) for name in usable]


def _prepare_bound_embeddings(targets: list[tuple[str, dict]], *, probe_only=False) -> None:
    """Start verified local model loads while this thread goes on to import the retrievers."""
    import httpx

    from deeptutor.services.embedding.local_retrieval_protocol import (
        advertised_protocol,
        capability_url,
    )
    from deeptutor.services.rag.embedding_binding import (
        binding_status,
        load_catalog,
        uses_bound_embedding,
    )

    models_by_health_url: dict[str, set[str]] = {}
    catalog = None
    for _, entry in targets:
        try:
            if (
                entry.get("needs_reindex")
                or not entry.get("embedding_selection")
                or not uses_bound_embedding(entry)
            ):
                continue
            if catalog is None:
                catalog = load_catalog()
            status, config = binding_status(entry, catalog=catalog)
            if status != "ready" or config is None:
                continue
            health_url = capability_url(config.effective_url or config.base_url, config.model)
            if health_url:
                models_by_health_url.setdefault(health_url, set()).add(config.model)
        except Exception:
            logger.debug("Optional local embedding binding unavailable", exc_info=True)

    # Two textbooks can bind different model names on the same endpoint.
    for health_url, models in models_by_health_url.items():
        try:
            with httpx.Client(trust_env=False, follow_redirects=False, timeout=0.6) as client:
                response = client.get(health_url)
                response.raise_for_status()
                body = response.json()
                if not isinstance(body, dict) or body.get("loaded") is not False:
                    continue
                for model in models:
                    try:
                        capability = advertised_protocol(body, model)
                    except ValueError:
                        continue
                    if (
                        not probe_only
                        and capability
                        and capability.get("prepare_embedding") is True
                    ):
                        url = health_url.removesuffix("/health") + "/v1/local-retrieval/prepare"
                        client.post(url).raise_for_status()
                        break
        except Exception:  # The real search owns any binding or availability error.
            logger.debug("Optional local embedding preparation unavailable", exc_info=True)


def _warm() -> None:
    started = time.perf_counter()
    _update(status="running", started_at=time.time(), progress=5)
    warmed: list[dict[str, Any]] = []
    # DEEPTUTOR_PATCH: warmup_failure_state
    failures: list[dict[str, Any]] = []
    stages: list[dict[str, Any]] = []
    tick = time.perf_counter()

    def mark(label: str) -> None:
        nonlocal tick
        now = time.perf_counter()
        stages.append({"stage": label, "seconds": round(now - tick, 2)})
        tick = now
        _update(stages=list(stages))

    try:
        candidates = _kb_candidates()
        if not candidates:
            _update(
                status="skipped",
                stage="没有可预热的本地知识库",
                finished_at=time.time(),
                seconds=round(time.perf_counter() - started, 2),
                progress=100,
            )
            logger.info("warm-up skipped: no local native/hybrid knowledge base")
            return

        _prepare_bound_embeddings(candidates, probe_only=True)
        import httpx

        from deeptutor.services.embedding.local_retrieval_protocol import loopback_health_url
        from deeptutor.services.rag.pipelines.native.config import (
            retrieval_config_from_settings,
        )

        settings = retrieval_config_from_settings()
        health = (
            loopback_health_url(settings.reranker_api_url, expected_path="/v1/rerank")
            if settings.reranker_api_url and settings.reranker_model
            else None
        )
        if health:
            with httpx.Client(trust_env=False, follow_redirects=False, timeout=2) as client:
                with client.stream("GET", health) as response:
                    response.raise_for_status()
        mark("核对本地向量服务")
        from deeptutor.services.path_service import get_path_service
        from deeptutor.services.storage.sqlite_conn import open_sqlite

        root = get_path_service().get_knowledge_bases_root()
        for kb_name, _ in candidates:
            # Read only existing metadata in indexed pools. Opening a read-only
            # connection cannot create a version, a corpus, or any model client.
            for db in (root / kb_name / ".vector-pools").glob("*/*/vector_meta.sqlite3"):
                with open_sqlite(db.resolve().as_uri() + "?mode=ro", uri=True) as conn:
                    conn.execute("SELECT 1 FROM files LIMIT 1").fetchone()
        mark("核对本地检索元数据")
        total = time.perf_counter() - started
        _update(
            status="ready",
            failures=list(failures),
            stage="就绪",
            finished_at=time.time(),
            seconds=round(total, 2),
            search_seconds=round(sum(item["seconds"] for item in warmed), 2),
            progress=100,
        )
        logger.info("warm-up finished in %.1fs (warmed %s)", total, warmed)
    except Exception as exc:  # keep the app usable even if warm-up fails
        logger.exception("warm-up failed")
        _update(
            status="error",
            stage="预热失败",
            error=f"{type(exc).__name__}: {exc}",
            finished_at=time.time(),
            seconds=round(time.perf_counter() - started, 2),
        )


def start_background() -> None:
    """Start the warm-up thread once (safe to call repeatedly)."""
    global _THREAD
    if os.environ.get("DEEPTUTOR_WARMUP", "1") in ("0", "false", "False", ""):
        _update(status="skipped", stage="已通过 DEEPTUTOR_WARMUP 关闭", progress=100)
        return
    with _LOCK:
        if _THREAD is not None and _THREAD.is_alive():
            return
        if _STATE["status"] == "ready":
            return
        _THREAD = threading.Thread(target=_warm, name="deeptutor-warmup", daemon=True)
        _THREAD.start()


def _splash_html() -> str:
    target = f"http://{FRONTEND_HOST}:{FRONTEND_PORT}/chat"
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>DeepTutor 启动中</title>
<style>
  :root {{ color-scheme: dark; }}
  body {{ margin:0; height:100vh; display:flex; align-items:center; justify-content:center;
         background:#0e1116; color:#e6e9ef;
         font-family:"Segoe UI Variable Display","Segoe UI",system-ui,-apple-system,sans-serif; }}
  .card {{ width:420px; text-align:center; }}
  .mark {{ width:74px;height:74px;margin:0 auto 22px;border-radius:20px;
          background:linear-gradient(160deg,#406EEB,#844AE8);display:flex;
          align-items:center;justify-content:center;box-shadow:0 12px 32px rgba(64,110,235,.35); }}
  .mark svg {{ width:46px;height:46px; }}
  .mark {{ animation:pulse 2.4s ease-in-out infinite; }}
  @keyframes pulse {{ 0%,100% {{ transform:scale(1); }} 50% {{ transform:scale(1.04); }} }}
  h1 {{ font-size:17px;font-weight:600;margin:0 0 8px;letter-spacing:.2px; }}
  p  {{ font-size:13px;color:#8b93a7;margin:0 0 22px;min-height:18px; }}
  .bar {{ height:4px;border-radius:2px;background:#1b2030;overflow:hidden; }}
  .bar > i {{ display:block;height:100%;width:6%;border-radius:2px;
             background:linear-gradient(90deg,#406EEB,#844AE8);transition:width .5s ease; }}
  .hint {{ margin-top:14px;font-size:11.5px;color:#5f6779;min-height:16px; }}
</style></head>
<body><div class="card">
  <div class="mark"><svg viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="1.6"
       stroke-linecap="round" stroke-linejoin="round">
    <path d="M3 5.5c2.6-1 5.4-1 6.9.5L12 8l2.1-2c1.5-1.5 4.3-1.5 6.9-.5v12c-2.6-1-5.4-1-6.9.5L12 20l-2.1-2c-1.5-1.5-4.3-1.5-6.9-.5z"/>
    <path d="M12 8v12"/></svg></div>
  <h1>DeepTutor 正在启动</h1>
  <p id="stage">正在准备本地模型与索引…</p>
  <div class="bar"><i id="fill"></i></div>
  <div class="hint" id="hint">正在准备检索组件，实际查询时间取决于材料与模型服务</div>
</div>
<script>
const target = {json.dumps(target)};
const stageEl = document.getElementById('stage');
const fillEl = document.getElementById('fill');
const hintEl = document.getElementById('hint');
let progress = 6, done = false;

function setProgress(value) {{
  progress = Math.max(progress, Math.min(99, value));
  fillEl.style.width = progress + '%';
}}
setProgress(6);

async function poll() {{
  if (done) return;
  try {{
    const r = await fetch('/api/warmup', {{cache: 'no-store'}});
    const s = await r.json();
    if (s.stage) stageEl.textContent = s.stage;
    if (typeof s.progress === 'number') setProgress(s.progress);
    const st = s.status;
    if (st === 'ready' && s.frontend_ready) {{
      done = true;
      fillEl.style.width = '100%';
      stageEl.textContent = '准备完成，正在进入…';
      hintEl.textContent = s.seconds ? `预热用时 ${{s.seconds}} 秒` : '';
      setTimeout(() => location.replace(target), 320);
      return;
    }}
    if (st === 'skipped' && s.frontend_ready) {{
      done = true;
      location.replace(target);
      return;
    }}
    // DEEPTUTOR_PATCH: warmup_failure_state
    // A failed warm-up is a dead retrieval stack: stop here, say why, and make
    // entering the app an explicit choice instead of an automatic one.
    if (st === 'error') {{
      done = true;
      fillEl.style.width = '100%';
      fillEl.style.background = '#e5484d';
      stageEl.textContent = '预热失败：' + (s.stage || '检索服务不可用');
      hintEl.textContent = s.error || '检索服务没有就绪；现在进入的话第一次提问会直接报错。';
      hintEl.style.color = '#f0a4a6';
      const box = document.createElement('div');
      box.style.cssText = 'margin-top:18px;display:flex;gap:10px;justify-content:center';
      const retry = document.createElement('button');
      retry.textContent = '重试预热';
      retry.style.cssText = 'padding:8px 18px;border-radius:8px;border:0;' +
        'background:#406EEB;color:#fff;font-size:13px;cursor:pointer';
      retry.onclick = async () => {{
        retry.disabled = true;
        retry.textContent = '正在重试…';
        try {{ await fetch('/api/warmup', {{method: 'POST'}}); }} catch (e) {{}}
        done = false;
        progress = 6;
        hintEl.style.color = '';
        document.querySelectorAll('.card .actions').forEach(el => el.remove());
        setTimeout(poll, 600);
      }};
      box.className = 'actions';
      const enter = document.createElement('a');
      enter.textContent = '仍要进入';
      enter.href = target;
      enter.style.cssText = 'padding:8px 14px;border-radius:8px;border:1px solid #3a4250;' +
        'color:#c8cdd8;font-size:13px;text-decoration:none';
      box.append(retry, enter);
      document.querySelector('.card').appendChild(box);
      return;
    }}
  }} catch (e) {{
    stageEl.textContent = '正在等待后端…';
  }}
  setTimeout(poll, 650);
}}
poll();
</script></body></html>"""


@router.get("/starting", response_class=HTMLResponse, include_in_schema=False)
async def starting_page() -> HTMLResponse:
    """Splash shown by the launcher while the models warm up."""
    return HTMLResponse(_splash_html(), headers={"Cache-Control": "no-store"})


@router.get(
    "/api/warmup",
    response_model=health_responses.WarmupStateResponse,
    response_model_exclude_unset=True,
)
async def warmup_state() -> dict[str, Any]:
    """Public readiness probe (used by the splash page and the launcher)."""
    state = get_state()
    # Startup is public; knowledge-base names and provider exceptions are not.
    status = state.get("status", "idle")
    return {
        "status": status,
        "stage": {
            "idle": "等待预热",
            "running": "准备检索组件",
            "ready": "就绪",
            "skipped": "跳过预热",
            "error": "检索预热失败",
        }.get(status, "准备中"),
        "progress": state.get("progress", 0),
        "seconds": state.get("seconds"),
        "frontend_ready": state.get("frontend_ready", False),
        "error": "请登录后查看服务日志或由管理员重试" if status == "error" else "",
        "failure_count": len(state.get("failures") or []),
        "warmed_count": len(state.get("warmed") or []),
    }


@router.post(
    "/api/warmup",
    dependencies=[Depends(require_admin)],
    response_model=health_responses.WarmupStartResponse,
    response_model_exclude_unset=True,
)
async def warmup_start() -> dict[str, Any]:
    start_background()
    return await warmup_state()
