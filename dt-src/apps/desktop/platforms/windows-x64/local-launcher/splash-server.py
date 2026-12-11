#!/usr/bin/env python
"""Same-origin splash server for the DeepTutor desktop client.

Why this exists
---------------
The desktop shortcut used to open the app window only *after* the backend was
listening (~12 s of nothing), so the first thing a user saw was a black window
or a blank page.  This server listens within a fraction of a second and serves a
self-contained progress page, so the window appears immediately and shows real
warm-up progress.

It also removes every cross-origin headache: the page is served from the same
origin as /api/entry-state. The separate /api/state serves retrieval warm-up progress.

Features that map to the A-items of the UX checklist
----------------------------------------------------
A7  failure classification  -> /api/diagnose turns "nothing happens" into one of
                              backend-down / frontend-down / embedding-down /
                              slow, each with a concrete hint.
A9  expandable boot detail  -> the page has a collapsible panel with per-service
                              state, the warm-up stage list and log tails.
A10 port shifting           -> ports come from data/ports.env (pick-ports.py),
                              nothing here assumes 8001/3782.
A11 first-run checklist     -> /api/diagnose reports model / auth / knowledge
                              base readiness so a fresh install says what is
                              still missing instead of silently idling.
A12 warm-up badge           -> /badge.js is injected into the app pages; it keeps
                              a small corner pill visible until warm-up is done.

Environment:
    SPLASH_PORT         listen port (default 8099)
    DEEPTUTOR_HOME      install root (default: parent of this file's folder)
    SPLASH_IDLE_SECONDS shut down after this many seconds without a request
                        (default 300, 0 = keep running)
"""

from __future__ import annotations

import hashlib
import http.server
import json
import os
import socket
import socketserver
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

HOST = "127.0.0.1"
PORT = int(os.environ.get("SPLASH_PORT", "8099"))
IDLE_SECONDS = int(os.environ.get("SPLASH_IDLE_SECONDS", "300"))
STARTED_AT = time.monotonic()
LOCAL_HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))
ROOT = Path(os.environ.get("DEEPTUTOR_HOME") or Path(__file__).resolve().parents[1])
DATA = ROOT / "data"

EMBEDDING_PORT = int(os.environ.get("DT_EMBEDDING_PORT", "8123"))


def _own_port() -> int:
    """The port this process is actually serving on (env or data\\ports.env)."""
    try:
        for line in (DATA / "ports.env").read_text(encoding="utf-8").splitlines():
            key, _, raw = line.partition("=")
            if key == "SPLASH_PORT" and raw.strip().isdigit():
                return int(raw.strip())
    except OSError:
        pass
    return PORT

_last_request = time.time()


# --------------------------------------------------------------------------- ports
def _ports() -> dict:
    """Ports chosen by pick-ports.py, falling back to the historical defaults."""
    values = {"BACKEND_PORT": 8001, "FRONTEND_PORT": 3782}
    try:
        for line in (DATA / "ports.env").read_text(encoding="utf-8").splitlines():
            key, _, raw = line.partition("=")
            if key in values and raw.strip().isdigit():
                values[key] = int(raw.strip())
    except OSError:
        pass
    return values


def _urls() -> tuple[str, str]:
    ports = _ports()
    return (
        f"http://127.0.0.1:{ports['BACKEND_PORT']}",
        f"http://127.0.0.1:{ports['FRONTEND_PORT']}",
    )


def _probe(port: int, timeout: float = 0.25) -> bool:
    try:
        with socket.create_connection((HOST, port), timeout=timeout):
            return True
    except OSError:
        return False


# ------------------------------------------------------------------------ backend
def _entry_state() -> dict:
    """Application readiness and the optional search warm-up have different lifetimes."""
    backend, frontend = _urls()
    try:
        with LOCAL_HTTP.open(f"{backend}/health/ready", timeout=1.2) as response:
            ready = json.load(response).get("status") == "ready"
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            # Older desktop backends only expose the warm-up endpoint.
            try:
                with LOCAL_HTTP.open(f"{backend}/api/warmup", timeout=1.2) as response:
                    legacy = json.load(response)
                ready = isinstance(legacy, dict) and "progress" in legacy and "status" in legacy
            except (OSError, ValueError):
                ready = False
        else:
            ready = False
    except (OSError, ValueError, AttributeError):
        ready = False
    if not ready:
        return {"reachable": False}

    # A listening socket alone also accepts connections while Next is booting.
    try:
        request = urllib.request.Request(f"{frontend}/chat", method="HEAD")
        with LOCAL_HTTP.open(request, timeout=1.5) as response:
            frontend_ready = response.status == 200 and response.headers.get_content_type() == "text/html"
    except (OSError, ValueError):
        frontend_ready = False
    existing_account = (DATA / "system" / "auth" / "users.json").is_file()
    return {"reachable": True, "status": "ready" if frontend_ready else "idle",
            "stage": "正在打开学习界面" if frontend_ready else "正在启动界面",
            "frontend_ready": frontend_ready, "learning_ready": frontend_ready and existing_account}


def _warmup_state() -> dict:
    """Forward actual retrieval progress for the badge and service details."""
    backend, _ = _urls()
    try:
        with LOCAL_HTTP.open(f"{backend}/api/warmup", timeout=0.8) as response:
            state = json.load(response)
        if not isinstance(state, dict):
            return {"reachable": False}
    except (OSError, ValueError):
        return {"reachable": False}
    return {**state, "reachable": True, "frontend_ready": _probe(_ports()["FRONTEND_PORT"])}


def _tail(path: Path, lines: int = 4) -> list[str]:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    rows = [row.rstrip() for row in text.splitlines() if row.strip()]
    return rows[-lines:]


def _first_run() -> dict:
    """A11: what a fresh install still lacks, read straight from disk."""
    checks: list[dict] = []

    catalog = DATA / "user" / "settings" / "model_catalog.json"
    llm_ready = False
    try:
        payload = json.loads(catalog.read_text(encoding="utf-8"))
        services = payload.get("services") or {}
        llm = services.get("llm") or {}
        llm_ready = bool(llm.get("active_model_id") and (llm.get("profiles") or []))
    except (OSError, json.JSONDecodeError):
        pass
    checks.append({"key": "llm", "label": "大模型已配置", "ok": llm_ready})

    users = DATA / "system" / "auth" / "users.json"
    checks.append({"key": "account", "label": "账号已创建", "ok": users.exists()})

    kbs = DATA / "knowledge_bases" / "kb_config.json"
    count = 0
    try:
        payload = json.loads(kbs.read_text(encoding="utf-8"))
        entries = payload.get("knowledge_bases", payload)
        if isinstance(entries, dict):
            count = sum(name != "defaults" for name in entries)
    except (OSError, json.JSONDecodeError, TypeError):
        count = 0
    checks.append({"key": "kb", "label": f"知识库（{count} 个）", "ok": count > 0})

    checks.append(
        {"key": "embedding", "label": f"本地 embedding 服务（{EMBEDDING_PORT}）",
         "ok": _probe(EMBEDDING_PORT)}
    )
    return {"checks": checks, "complete": all(item["ok"] for item in checks)}


def _diagnose() -> dict:
    """A7: classify a boot that is not progressing."""
    ports = _ports()
    _, frontend_url = _urls()
    backend_port = ports["BACKEND_PORT"]
    frontend_port = ports["FRONTEND_PORT"]
    state = _entry_state()

    services = {
        "backend": {"port": backend_port, "up": state.get("reachable", False)},
        "frontend": {"port": frontend_port, "up": _probe(frontend_port)},
        "embedding": {"port": EMBEDDING_PORT, "up": _probe(EMBEDDING_PORT)},
    }
    base = {"services": services, "first_run": _first_run(), "frontendBase": frontend_url}

    if not services["backend"]["up"]:
        log = _tail(DATA / "backend.out.log")
        crashed = any(marker in row for row in log for marker in
                      ("Traceback (most recent call last)", "Error loading ASGI app", "Application startup failed", "ModuleNotFoundError"))
        listening = _probe(backend_port, .1)
        elapsed = time.monotonic() - STARTED_AT
        if not crashed and elapsed < 90:
            return {**base, "classification": "starting", "title": "正在启动本地服务",
                    "hint": "服务就绪后会自动进入主页。", "log": []}
        return {**base, "classification": "backend-down", "title": "本地服务启动失败" if crashed else "本地服务响应超时",
                "hint": "后端报告启动错误，详情见下方日志。" if crashed else (
                    f"端口 {backend_port} 已建立连接，仍在等待就绪响应。" if listening else
                    f"等候了 {int(elapsed)} 秒，尚未连接到本机端口 {backend_port}。"),
                "log": log}

    if not services["frontend"]["up"]:
        return {
            **base,
            "classification": "frontend-down",
            "title": "界面服务没起来",
            "hint": f"接口已就绪，但前端 {frontend_port} 没有监听；日志末尾见下。",
            "log": _tail(DATA / "frontend.out.log"),
        }

    warmup = _warmup_state()
    if warmup.get("status") == "running" and not services["embedding"]["up"]:
        return {
            **base,
            "classification": "embedding-down",
            "title": "预热会慢一些",
            "hint": (
                f"本地 embedding 服务（{EMBEDDING_PORT}）没启动，首轮预热要现加载模型。"
                " 稍等即可，也可以在设置里检查模型服务。"
            ),
            "log": _tail(DATA / "local-embed.log"),
        }

    if warmup.get("status") == "error":
        return {
            **base,
            "classification": "warmup-error",
            "title": "预热没成功",
            "hint": (
                "检索栈没就绪，先进界面会让第一次提问直接报错；按下面的原因修好再重试。"
                if services["embedding"]["up"]
                else f"本地 embedding 服务（{EMBEDDING_PORT}）没启动，检索栈起不来；"
                "把它拉起来后点「重试预热」。"
            ),
            "log": _tail(DATA / "local-embed.log" if not services["embedding"]["up"] else DATA / "backend.out.log"),
        }

    return {**base, "classification": "ok", "title": "启动中", "hint": "", "log": []}


def _state_payload() -> dict:
    payload = _warmup_state()
    payload["ports"] = _ports()
    return payload


# --------------------------------------------------------------------------- page
BRAND = ROOT / "brand"
# The splash page only ever asks for these; no generic static handler on purpose.
BRAND_FILES = {
    "splash-mark.png",
    "favicon-32x32.png",
    "favicon-16x16.png",
    "favicon.ico",
    "apple-touch-icon.png",
}

PAGE = """<!doctype html>
<html lang="zh-CN" translate="no" class="notranslate"><head><meta name="google" content="notranslate"><meta charset="utf-8"><title>Lucern · 澄灯</title><link rel="icon" type="image/png" sizes="32x32" href="/brand/favicon-32x32.png">
<style>
 :root{color-scheme:light}
 *{box-sizing:border-box}html,body{width:100%;height:100%;margin:0}
 body{position:relative;background:radial-gradient(64% 56% at 50% 37%,rgba(250,224,178,.24) 0%,rgba(250,246,236,.44) 48%,rgba(255,255,255,0) 100%),linear-gradient(180deg,#FFFFFF 0%,#FDFBF7 100%);
   color:#161412;font:13px/1.5 "Segoe UI Variable Text",-apple-system,BlinkMacSystemFont,"SF Pro Text","Segoe UI","PingFang SC","Microsoft YaHei UI",sans-serif;
   -webkit-font-smoothing:antialiased;user-select:none;overflow:hidden;display:flex;flex-direction:column;align-items:center;justify-content:center;-webkit-app-region:drag}
 body::after{content:"";position:fixed;inset:0;border:1px solid rgba(20,18,16,.085);pointer-events:none}
 .close-btn{position:fixed;top:12px;right:12px;width:28px;height:28px;border:0;border-radius:999px;background:transparent;color:rgba(22,20,18,.24);
   display:grid;place-items:center;cursor:pointer;-webkit-app-region:no-drag;transition:background-color 160ms ease,color 160ms ease;z-index:10}
 .close-btn:hover{background:rgba(22,20,18,.06);color:rgba(22,20,18,.80)}
 .stage{position:relative;width:100%;height:100%;display:flex;flex-direction:column;align-items:center;justify-content:center;padding-bottom:42px}
 .mark-stage{position:relative;width:96px;height:96px;display:grid;place-items:center}
 .orbit{position:absolute;top:50%;left:50%;transform:translate(-50%,-50%);border-radius:50%;pointer-events:none}
 .orbit-1{width:148px;height:148px;border:1px solid rgba(20,18,16,.045)}
 .orbit-2{width:214px;height:214px;border:1px solid rgba(20,18,16,.025)}
 .halo{position:absolute;top:50%;left:50%;width:224px;height:224px;border-radius:50%;
   background:radial-gradient(circle,rgba(244,189,108,.22) 0%,rgba(244,189,108,.05) 48%,transparent 72%);
   pointer-events:none;animation:breathe 3.8s ease-in-out infinite}
 .mark{position:relative;width:96px;height:96px;display:block;
   filter:drop-shadow(0 14px 30px rgba(24,18,10,.09)) drop-shadow(0 2px 6px rgba(24,18,10,.045))}
 .flame,.aura{transform-origin:64px 65.5px;animation:hearthPulse 3.8s ease-in-out infinite}
 .brand-lockup{position:relative;margin-top:22px;display:flex;flex-direction:column;align-items:center;text-align:center}
 .brand-name{display:flex;align-items:center;gap:10px;line-height:1}
 .brand-en{font-family:"Segoe UI Variable Display",-apple-system,BlinkMacSystemFont,"SF Pro Display","Segoe UI",sans-serif;font-size:21px;font-weight:600;letter-spacing:.055em;color:#161412}
 .brand-rule{width:1px;height:13px;background:rgba(22,20,18,.16)}
 .brand-zh{font-size:13.5px;font-weight:500;letter-spacing:.16em;color:#655C52;padding-top:1px}
 .brand-sub{margin-top:8px;font-size:11px;font-weight:400;letter-spacing:.11em;color:#9A9083}
 .footer{position:fixed;left:0;right:0;bottom:26px;display:flex;flex-direction:column;align-items:center;gap:9px}
 .progress-track{position:relative;width:216px;height:2px;border-radius:999px;background:rgba(20,18,16,.065);overflow:hidden}
 .progress-bar{position:absolute;inset:0 auto 0 0;width:46%;border-radius:999px;
   background:linear-gradient(90deg,rgba(224,158,64,0) 0%,rgba(224,158,64,.52) 26%,rgba(196,118,30,.90) 54%,rgba(224,158,64,.44) 80%,rgba(224,158,64,0) 100%);
   animation:filamentGlide 2.1s cubic-bezier(.4,0,.2,1) -0.65s infinite}
 .status{font-size:11px;font-weight:400;letter-spacing:.04em;color:#8C8377}
 .recovery{display:none;align-items:center;gap:8px;margin-top:2px;-webkit-app-region:no-drag}
 .recovery.show{display:flex}
 .action-btn{font:11.5px/1 "Segoe UI","PingFang SC",system-ui,sans-serif;padding:7px 16px;border-radius:999px;border:1px solid rgba(23,21,18,.14);
   background:#FFFFFF;color:#161412;cursor:pointer;box-shadow:0 2px 8px rgba(24,18,10,.05);transition:background-color 140ms ease}
 .action-btn:hover{background:#F5EFE4}
 @keyframes hearthPulse{0%,100%{transform:scale(.985);opacity:.80}50%{transform:scale(1.04);opacity:1}}
 @keyframes breathe{0%,100%{opacity:.72;transform:translate(-50%,-50%) scale(.98)}50%{opacity:1;transform:translate(-50%,-50%) scale(1.03)}}
 @keyframes filamentGlide{0%{transform:translateX(-110%)}100%{transform:translateX(250%)}}
 @media (prefers-reduced-motion:reduce){*,*::before{animation:none!important}.halo{transform:translate(-50%,-50%)!important}.progress-bar{left:27%;transform:none!important}}
</style></head>
<body>
 <button class="close-btn" type="button" aria-label="关闭" onclick="window.close()">
  <svg width="11" height="11" viewBox="0 0 12 12" fill="none"><path d="M2.5 2.5L9.5 9.5M9.5 2.5L2.5 9.5" stroke="currentColor" stroke-width="1.35" stroke-linecap="round"/></svg>
 </button>
 <main class="stage">
  <div class="mark-stage" aria-label="Lucern">
   <div class="orbit orbit-2"></div>
   <div class="orbit orbit-1"></div>
   <div class="halo"></div>
   <svg class="mark" viewBox="0 0 128 128" fill="none" aria-hidden="true">
    <defs>
     <linearGradient id="tileBg" x1="16" y1="6" x2="112" y2="122" gradientUnits="userSpaceOnUse"><stop offset="0%" stop-color="#FFFDF9"/><stop offset="56%" stop-color="#FAF7F0"/><stop offset="100%" stop-color="#F2ECE0"/></linearGradient>
     <radialGradient id="outerAura" cx="64" cy="65" r="44" gradientUnits="userSpaceOnUse"><stop offset="0%" stop-color="#F5BC6B" stop-opacity="0.56"/><stop offset="46%" stop-color="#F2BE74" stop-opacity="0.28"/><stop offset="78%" stop-color="#EBB467" stop-opacity="0.11"/><stop offset="100%" stop-color="#FAF7F0" stop-opacity="0"/></radialGradient>
     <radialGradient id="coreFlame" cx="64" cy="65.5" r="18.5" gradientUnits="userSpaceOnUse"><stop offset="0%" stop-color="#FFFDF5" stop-opacity="1"/><stop offset="42%" stop-color="#FCE0AE" stop-opacity="0.96"/><stop offset="80%" stop-color="#EAA64E" stop-opacity="0.56"/><stop offset="100%" stop-color="#E49E48" stop-opacity="0"/></radialGradient>
     <radialGradient id="pageInk" cx="64" cy="65.5" r="30" gradientUnits="userSpaceOnUse"><stop offset="0%" stop-color="#7A5226"/><stop offset="30%" stop-color="#2D1E11"/><stop offset="60%" stop-color="#151311"/><stop offset="100%" stop-color="#0E0D0C"/></radialGradient>
    </defs>
    <rect x="4" y="4" width="120" height="120" rx="28" fill="url(#tileBg)" stroke="#171512" stroke-opacity="0.09" stroke-width="1.25"/>
    <circle class="aura" cx="64" cy="65" r="43" fill="url(#outerAura)"/>
    <circle cx="64" cy="64" r="43.8" stroke="#141210" stroke-width="2.2"/>
    <circle class="flame" cx="64" cy="65.5" r="18.5" fill="url(#coreFlame)"/>
    <path d="M34.0 44.2 L37.3 44.2 L37.3 79.8 C47.6 81.1 56.9 85.6 62.8 95.4 C56.6 88.4 47.0 84.0 34.0 83.7 Z" fill="#141210"/>
    <path d="M94.0 44.2 L90.7 44.2 L90.7 79.8 C80.4 81.1 71.1 85.6 65.2 95.4 C71.4 88.4 81.0 84.0 94.0 83.7 Z" fill="#141210"/>
    <path d="M40.3 36.8 C50.5 38.0 59.8 43.2 62.6 51.4 C63.2 54.4 60.4 59.2 56.0 65.4 C60.4 71.6 63.0 76.6 62.8 82.0 L62.8 94.2 C58.6 85.2 50.2 79.8 40.3 77.7 Z" fill="url(#pageInk)"/>
    <path d="M87.7 36.8 C77.5 38.0 68.2 43.2 65.4 51.4 C64.8 54.4 67.6 59.2 72.0 65.4 C67.6 71.6 65.0 76.6 65.2 82.0 L65.2 94.2 C69.4 85.2 77.8 79.8 87.7 77.7 Z" fill="url(#pageInk)"/>
   </svg>
  </div>
  <div class="brand-lockup">
   <div class="brand-name"><span class="brand-en">Lucern</span><span class="brand-rule" aria-hidden="true"></span><span class="brand-zh">澄灯</span></div>
   <div class="brand-sub">A quiet light for deep minds</div>
  </div>
 </main>
 <footer class="footer">
  <div class="progress-track" id="track"><div class="progress-bar"></div></div>
  <div class="status" id="status">正在启动本地工作台</div>
  <div class="recovery" id="recovery">
   <button class="action-btn" id="retry" type="button">重新连接</button>
  </div>
 </footer>
<script>
const recovery=document.getElementById('recovery');
const statusEl=document.getElementById('status');
const trackEl=document.getElementById('track');
document.getElementById('retry').onclick=()=>location.reload();
let done=false,started=Date.now();
function setStatus(text){ if(statusEl && text && statusEl.textContent!==text) statusEl.textContent=text; }
function enterApp(){
  if(done) return;
  done=true;
  setStatus('正在进入工作台');
  location.replace(%FRONTEND%+'/chat');
}
async function tick(){
  let s=null;
  try{ s=await (await fetch('/api/entry-state',{cache:'no-store'})).json(); }catch(e){}
  if(s && s.reachable && (s.learning_ready || ((s.status==='ready'||s.status==='skipped') && s.frontend_ready))){
    enterApp();
    return;
  }
  if(s){
    if(s.reachable && !s.frontend_ready) setStatus('正在准备学习界面');
    else if(!s.reachable && s.frontend_ready) setStatus('正在唤醒本地引擎');
    else setStatus('正在启动本地工作台');
  }
  const waited=Math.round((Date.now()-started)/1000);
  if(waited>=25){
    try{
      const d=await (await fetch('/api/diagnose',{cache:'no-store'})).json();
      if(d && !['ok','starting'].includes(d.classification)){
        setStatus(d.title || '本地服务响应超时');
        if(trackEl) trackEl.style.display='none';
        recovery.classList.add('show');
      }
    }catch(e){}
  }
}
(async function poll(){try{await tick();}finally{if(!done)setTimeout(poll,350);}})();
</script></body></html>"""


def _page_build() -> str:
    return hashlib.sha256(PAGE.encode("utf-8")).hexdigest()[:16]

BADGE_JS = """(function(){
  var done=false, tried=0;
  function poll(){
    if(done) return;
    fetch('http://127.0.0.1:%PORT%/api/state',{cache:'no-store'})
      .then(function(r){return r.json()})
      .then(function(s){
        var el=document.getElementById('__dt_warm');
        if(!s||!s.reachable){tried++;return}
        if((s.status==='ready'||s.status==='skipped') && s.frontend_ready){
          done=true; if(el){el.style.opacity='0';setTimeout(function(){el.remove()},400);} return;
        }
        if(!el){
          el=document.createElement('div');el.id='__dt_warm';
          el.style.cssText='position:fixed;right:14px;bottom:14px;z-index:2147483000;'+
            'padding:7px 12px;border-radius:999px;font:12px/1.4 "Segoe UI",system-ui;'+
            'color:#dfe4ee;background:rgba(24,30,44,.92);border:1px solid #2b3448;'+
            'box-shadow:0 6px 20px rgba(0,0,0,.35);transition:opacity .4s';
          document.body.appendChild(el);
        }
        var p=typeof s.progress==='number'?s.progress:5;
        el.textContent='正在预热检索 '+(s.stage?('· '+s.stage+' '):'')+p+'%';
      })
      .catch(function(){})
      .then(function(){ if(!done) setTimeout(poll, 900); });
  }
  setTimeout(poll, 1200);
})();
"""


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args) -> None:  # keep the console clean
        pass

    def _send(self, code: int, body: bytes, content_type: str, extra: dict | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, payload: dict) -> None:
        self._send(200, json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8")

    def do_GET(self) -> None:  # noqa: N802 (http.server API)
        global _last_request
        _last_request = time.time()
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html", "/starting"):
            _, frontend = _urls()
            page = PAGE.replace("%FRONTEND%", json.dumps(frontend))
            self._send(200, page.encode("utf-8"), "text/html; charset=utf-8")
        elif path == "/badge.js":
            body = BADGE_JS.replace("%PORT%", str(PORT))
            self._send(200, body.encode("utf-8"), "application/javascript; charset=utf-8")
        elif path == "/api/entry-state":
            self._json(_entry_state())
        elif path == "/api/state":
            self._json(_state_payload())
        elif path == "/api/diagnose":
            payload = _diagnose()
            payload["logDir"] = str(DATA)
            self._json(payload)
        elif path == "/api/warmup-retry":
            # The splash page offers 「重试预热」 after a failed warm-up; the
            # backend only restarts it through POST /api/warmup.
            backend, _ = _urls()
            try:
                request = urllib.request.Request(f"{backend}/api/warmup", data=b"", method="POST")
                with LOCAL_HTTP.open(request, timeout=3) as response:
                    payload = json.loads(response.read().decode("utf-8") or "{}")
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
                self._json({"ok": False, "error": str(exc)})
                return
            payload["ok"] = True
            self._json(payload)
        elif path.startswith("/brand/"):
            name = path.rsplit("/", 1)[-1]
            asset = BRAND / name
            if name == "splash-mark.png":
                bundled = Path(__file__).resolve().parent / "native/brand-mark.png"
                if bundled.is_file():
                    asset = bundled
            if name in BRAND_FILES and asset.is_file():
                mime = "image/png" if name.endswith(".png") else "image/x-icon"
                self._send(200, asset.read_bytes(), mime)
            else:
                self._send(404, b"not found", "text/plain; charset=utf-8")
        elif path == "/health":
            self._json({"ok": True, "service": "deeptutor-splash", "build": _page_build(), "pid": os.getpid()})
        else:
            self._send(404, b"not found", "text/plain; charset=utf-8")


def _idle_watchdog() -> None:
    if IDLE_SECONDS <= 0:
        return
    while True:
        time.sleep(5)
        if time.time() - _last_request > IDLE_SECONDS:
            os._exit(0)


def main() -> int:
    if _probe(PORT):
        # Another instance already serves the splash page; nothing to do.
        return 0
    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.ThreadingTCPServer((HOST, PORT), Handler) as httpd:
        httpd.daemon_threads = True
        threading.Thread(target=_idle_watchdog, daemon=True).start()
        print(f"splash server on http://{HOST}:{PORT}", flush=True)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
