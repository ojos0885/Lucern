"""Background warm-up for the local knowledge-base stack.

Why this exists
---------------
The API process never imports torch / llama_index at boot (3.6 s cold start).
The *first* retrieval therefore pays for everything at once:

    import llama_index pipeline   4.2 s
    import torch                  3.9 s
    import sentence_transformers  9.9 s
    CrossEncoder load             2.4 s
    --------------------------------
    ~20 s of dead air on the first question

That is what makes the UI look frozen right after launch.  Warming the same
stack in a daemon thread as soon as the server is up moves that cost to a
moment when nobody is waiting on it, and `/starting` can show progress.

Disable with ``DEEPTUTOR_WARMUP=0``.
"""

from __future__ import annotations

import json
import logging
import os
import socket
import threading
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

logger = logging.getLogger(__name__)

router = APIRouter()

FRONTEND_HOST = os.environ.get("DEEPTUTOR_FRONTEND_HOST", "127.0.0.1")
FRONTEND_PORT = int(os.environ.get("DEEPTUTOR_FRONTEND_PORT", "3782"))
# LlamaIndex keeps at most two indexes in memory, so warming more than two is wasted.
MAX_KBS = max(1, int(os.environ.get("DEEPTUTOR_WARMUP_KBS", "2")))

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
    "error": "",
}
_THREAD: threading.Thread | None = None


def _update(**kwargs: Any) -> None:
    with _LOCK:
        _STATE.update(kwargs)


def get_state() -> dict[str, Any]:
    with _LOCK:
        snapshot = dict(_STATE)
        snapshot["warmed"] = list(_STATE.get("warmed") or [])
    snapshot["frontend_ready"] = _frontend_up()
    return snapshot


def _frontend_up() -> bool:
    try:
        with socket.create_connection((FRONTEND_HOST, FRONTEND_PORT), timeout=0.2):
            return True
    except OSError:
        return False


def _docstore_size(root: Path, name: str) -> int:
    """Size of the newest index — a decent proxy for how long it takes to warm."""
    total = 0
    try:
        for version in (root / name).glob("version-*"):
            docstore = version / "docstore.json"
            if docstore.is_file():
                total = max(total, docstore.stat().st_size)
    except OSError:
        return 0
    return total


def _kb_candidates() -> list[str]:
    """Local (llamaindex) knowledge bases, biggest index first."""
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
        if meta.get("rag_provider") not in (None, "llamaindex"):
            continue  # pageindex / graphrag are remote; warming them is a no-op
        if meta.get("status") not in (None, "ready"):
            continue
        usable.append(name)

    # Biggest index first (that is where the first query actually stalls); the
    # configured default wins ties so the "obvious" KB is still warmed.
    usable.sort(key=lambda name: (-_docstore_size(root, name), name != preferred, name))
    return usable


def _probe_remote_reranker(rerank_module) -> None:
    """Warm the embedding service's cross-encoder over loopback.

    The service pre-loads its reranker at boot; this call just makes sure it is
    reachable before the first real query, without importing torch here.
    """
    import json
    import urllib.request

    base = rerank_module.remote_rerank_url().rsplit("/v1/", 1)[0]
    try:
        with urllib.request.urlopen(base + "/health", timeout=5) as response:
            json.loads(response.read().decode("utf-8"))
    except Exception:
        logger.debug("embedding service health probe failed", exc_info=True)


def _warm() -> None:
    started = time.perf_counter()
    _update(status="running", started_at=time.time(), progress=5)
    warmed: list[dict[str, Any]] = []
    stages: list[dict[str, Any]] = []
    tick = time.perf_counter()

    def mark(label: str) -> None:
        nonlocal tick
        now = time.perf_counter()
        stages.append({"stage": label, "seconds": round(now - tick, 2)})
        tick = now
        _update(stages=list(stages))

    try:
        _update(stage="加载检索依赖", progress=12)
        from deeptutor.services.path_service import get_path_service
        from deeptutor.services.rag.pipelines.llamaindex import config as rag_config
        from deeptutor.services.rag.pipelines.llamaindex import rerank
        from deeptutor.services.rag.service import RAGService

        mark("import 检索依赖")
        try:
            settings = rag_config.retrieval_config_from_settings()
        except Exception:
            settings = None
        reranker = getattr(settings, "reranker_model", "") if settings else ""
        if reranker:
            if getattr(rerank, "remote_rerank_enabled", lambda: False)():
                # The cross-encoder lives in the embedding service; importing
                # torch here would cost ~13 s for nothing.
                _update(stage="预热重排服务", progress=25)
                _probe_remote_reranker(rerank)
                mark("探测远程重排")
            else:
                _update(stage=f"加载重排模型（{Path(str(reranker)).name}）", progress=25)
                rerank._load_cross_encoder(str(reranker))

        candidates = _kb_candidates()
        if not candidates:
            _update(
                status="skipped",
                stage="没有可预热的本地知识库",
                finished_at=time.time(),
                seconds=round(time.perf_counter() - started, 2),
                progress=100,
            )
            logger.info("warm-up skipped: no llamaindex knowledge base")
            return

        service = RAGService(
            kb_base_dir=str(get_path_service().get_knowledge_bases_root()),
            provider="llamaindex",
        )
        mark("构造 RAGService")
        import asyncio

        targets = candidates[:MAX_KBS]
        for index, kb_name in enumerate(targets):
            base = 35 + int(55 * index / len(targets))
            _update(stage=f"预热索引（{index + 1}/{len(targets)}）：{kb_name}", kb=kb_name, progress=base)
            search_started = time.perf_counter()
            try:
                asyncio.run(service.search("预热", kb_name))
            except Exception as exc:  # one bad KB must not abort the rest
                logger.warning("warm-up: %s failed (%s)", kb_name, exc)
                continue
            elapsed = time.perf_counter() - search_started
            mark(f"首次检索 {kb_name}")
            warmed.append({"kb": kb_name, "seconds": round(elapsed, 2)})
            _update(warmed=list(warmed))

        total = time.perf_counter() - started
        _update(
            status="ready",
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
  <div class="hint" id="hint">首次启动需要预热模型，之后查询会在 1 秒内返回</div>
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
    if ((st === 'skipped' || st === 'error') && s.frontend_ready) {{
      done = true;
      location.replace(target);
      return;
    }}
    if (st === 'error') hintEl.textContent = '预热失败，正在进入（首次查询可能较慢）';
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


@router.get("/api/warmup")
async def warmup_state() -> dict[str, Any]:
    """Public readiness probe (used by the splash page and the launcher)."""
    state = get_state()
    state.pop("started_at", None)
    return state


@router.post("/api/warmup")
async def warmup_start() -> dict[str, Any]:
    start_background()
    return get_state()
