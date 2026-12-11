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
origin as /api/state, which proxies the backend's /api/warmup.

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
def _warmup_state() -> dict:
    """Best-effort read of the backend's /api/warmup snapshot."""
    backend, _ = _urls()
    try:
        with urllib.request.urlopen(f"{backend}/api/warmup", timeout=0.8) as response:
            data = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
        return {"reachable": False}
    if not isinstance(data, dict):
        return {"reachable": False}
    ports = _ports()
    data["reachable"] = True
    data["frontend_ready"] = _probe(ports["FRONTEND_PORT"])
    return data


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
        count = len((payload.get("knowledge_bases") or {}) or payload)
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
    state = _warmup_state()

    services = {
        "backend": {"port": backend_port, "up": state.get("reachable", False)},
        "frontend": {"port": frontend_port, "up": _probe(frontend_port)},
        "embedding": {"port": EMBEDDING_PORT, "up": _probe(EMBEDDING_PORT)},
    }
    base = {"services": services, "first_run": _first_run(), "frontendBase": frontend_url}

    if not services["backend"]["up"]:
        log = _tail(DATA / "backend.out.log")
        crashed = any(
            marker in row
            for row in log
            for marker in ("Traceback", "Error", "error:", "Exception", "ModuleNotFound")
        )
        blocked = (ports.get("BACKEND_STATE") == "blocked")
        return {
            **base,
            "classification": "backend-down",
            "title": "本地服务没能启动",
            "hint": (
                f"8001 被其他程序占着，而且往后 20 个端口也不可用了；关掉占用者再点重试。"
                if blocked
                else "后端进程刚刚退出，日志末尾有报错。"
                if crashed
                else f"后端进程没有监听 {backend_port}，可能被安全软件拦截或端口被占用。"
            ),
            "log": log,
        }

    # The front-end check must not depend on the warm-up status: a ready backend
    # with a dead Next.js server still means "the user sees nothing".
    if not services["frontend"]["up"]:
        return {
            **base,
            "classification": "frontend-down",
            "title": "界面服务没起来",
            "hint": f"接口已就绪，但前端 {frontend_port} 没有监听；日志末尾见下。",
            "log": _tail(DATA / "frontend.out.log"),
        }

    if state.get("status") == "running" and not services["embedding"]["up"]:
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

    if state.get("status") == "error":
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
<html lang="zh-CN"><head><meta charset="utf-8"><title>DeepTutor</title><link rel="icon" type="image/png" sizes="32x32" href="/brand/favicon-32x32.png">
<style>
 :root{color-scheme:dark;--fg:#ece6df;--muted:#a49b93;--dim:#6d6661}
 *{box-sizing:border-box}html,body{height:100%;margin:0}
 body{background:
    radial-gradient(58% 44% at 16% 6%,rgba(143,182,220,.10),transparent 70%),
    radial-gradient(52% 40% at 84% 94%,rgba(231,180,138,.10),transparent 72%),
    radial-gradient(120% 120% at 50% 50%,#1c1816 0%,#161311 58%,#100e0d 100%);
   color:var(--fg);font-family:"Segoe UI Variable Display","Segoe UI",system-ui,sans-serif;
   display:flex;align-items:center;justify-content:center;user-select:none;overflow:hidden}
 .card{width:100%;max-width:520px;padding:0 56px;text-align:center}
 .mark-wrap{position:relative;width:132px;height:132px;margin:0 auto 24px;
   display:flex;align-items:center;justify-content:center}
 .mark-wrap::before{content:"";position:absolute;inset:-26px;border-radius:50%;opacity:0;
   background:radial-gradient(circle,rgba(231,180,138,.13),transparent 62%);
   animation:glow 1.8s ease-out .2s forwards}
 @keyframes glow{to{opacity:1}}
 .mark{width:120px;height:120px;display:block;opacity:0;transform:scale(.985);
   animation:settle .9s cubic-bezier(.22,.61,.36,1) .1s forwards}
 @keyframes settle{to{opacity:1;transform:scale(1)}}
 h1{font-size:17px;font-weight:600;margin:0 0 7px;letter-spacing:.2px}
 #stage{font-size:13px;color:var(--muted);margin:0 0 22px;min-height:18px}
 .bar{position:relative;height:2px;border-radius:2px;background:rgba(236,230,223,.10);
   overflow:hidden;margin:0 auto;max-width:300px}
 .bar>i{display:block;height:100%;width:6%;border-radius:2px;
   background:linear-gradient(90deg,rgba(143,182,220,.75),rgba(231,180,138,.85));
   transition:width .5s cubic-bezier(.22,.61,.36,1)}
 .bar.indeterminate>i{width:38%!important;
   background:linear-gradient(90deg,transparent,rgba(236,230,223,.45),transparent);
   animation:glide 2.6s ease-in-out infinite}
 @keyframes glide{0%{transform:translateX(-120%)}100%{transform:translateX(320%)}}
 #meta{margin-top:13px;font-size:11.5px;color:var(--dim);min-height:16px}
 #meta.warn{color:#d8a13a}
 details{margin-top:22px;text-align:center;font-size:11.5px;color:var(--dim)}
 summary{cursor:pointer;list-style:none;display:inline-block;color:var(--muted);font-size:11.5px}
 summary::-webkit-details-marker{display:none}
 summary::before{content:"▸ ";color:var(--dim)}
 details[open] summary::before{content:"▾ "}
 .panel{margin-top:9px;padding:12px 14px;border:1px solid #1d2333;border-radius:10px;background:#12161f;
   max-height:190px;overflow:auto;line-height:1.65;text-align:left}
 .row{display:flex;gap:8px}
 .dot{width:6px;height:6px;border-radius:50%;display:inline-block;margin-top:6px;flex:0 0 auto}
 .ok{background:#3aa76d}.bad{background:#c4534f}
 .k{color:var(--dim);min-width:118px}
 pre{margin:6px 0 0;white-space:pre-wrap;word-break:break-all;color:#7c8698;font-size:11px}
 .hint{margin-top:10px;color:#d8a13a;line-height:1.6}
 .fail{border-color:#4a2b2b;background:#1a1416}
 .actions{margin-top:12px;display:flex;gap:8px;justify-content:center}
 #setup{margin:16px auto 0;max-width:320px;text-align:left;font-size:12px;color:var(--muted);display:none}
 #setup .item{display:flex;gap:8px;align-items:flex-start;margin:4px 0}
 #setup a{color:#8fa6e8;text-decoration:none;margin-left:6px}
 #setup a:hover{text-decoration:underline}
 button{font:inherit;font-size:12px;padding:6px 14px;border-radius:8px;border:1px solid #2a3346;
   background:#1a2130;color:var(--fg);cursor:pointer}
 button:hover{background:#212a3c}
</style></head>
<body><div class="card">
 <div class="mark-wrap"><img class="mark" id="mark" src="/brand/splash-mark.png" alt=""></div>
 <h1>DeepTutor</h1>
 <p id="stage">正在启动本地服务…</p>
 <div class="bar indeterminate" id="bar"><i></i></div>
 <div id="meta">首次启动会预热检索模型，之后每次都是一秒内</div>
 <div id="setup"></div>
 <details id="detail"><summary>查看启动详情</summary><div class="panel" id="panel">读取中…</div></details>
</div>
<script>
const bar=document.getElementById('bar'),
      fill=bar.querySelector('i'),stageEl=document.getElementById('stage'),
      metaEl=document.getElementById('meta'),panel=document.getElementById('panel'),
      detail=document.getElementById('detail'),setup=document.getElementById('setup');
let progress=4,done=false,started=Date.now(),firstRunning=0,failShown=false,lastDiag=null,
    setupShown=false,errorBoxShown=false;

function setProgress(p){progress=Math.max(progress,Math.min(100,p));
  fill.style.width=progress+'%';}

function esc(s){return String(s).replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));}

// A11: on a fresh install show what is still missing, with a link to fix it.
// Rendered as a compact list under the progress bar; disappears once complete.
function renderSetup(d){
  const fr=d&&d.first_run;
  if(!fr||!fr.checks||!fr.checks.length||fr.complete){setup.style.display='none';return;}
  const hrefs={llm:'/settings/llm',account:'/settings/general',kb:'/settings/knowledge',embedding:'/settings/embedding'};
  setup.innerHTML='<div style="margin-bottom:6px;color:#8b93a7">首次使用还差这些：</div>'+
    fr.checks.filter(c=>!c.ok).map(c=>'<div class="item"><span class="dot bad"></span><span>'+
      esc(c.label)+'<a href="'+esc((d.frontendBase||'')+(hrefs[c.key]||'/settings'))+'">去配置 →</a></span></div>').join('');
  setup.style.display='block';
  setupShown=true;
}

function renderDetail(s,d){
  if(!d) return;
  const svc=d.services||{};
  const line=(name,info)=>'<div class="row"><span class="dot '+(info&&info.up?'ok':'bad')+'"></span>'+
      '<span class="k">'+esc(name)+'</span><span>'+esc((info?info.port:'')+' · '+(info&&info.up?'已就绪':'未启动'))+'</span></div>';
  let html=line('后端 API',svc.backend)+line('前端界面',svc.frontend)+line('embedding',svc.embedding);
  const stages=(s&&s.stages)||[];
  if(stages.length){
    html+='<div class="row" style="margin-top:8px"><span class="k">预热阶段</span><span></span></div>';
    html+=stages.map(x=>'<div style="padding-left:14px;color:#7c8698">· '+esc(x.label||'')+
      (x.seconds!=null?' ：'+esc(x.seconds)+' s':'')+'</div>').join('');
  }
  const fr=d.first_run||{};
  if(fr.checks&&fr.checks.length){
    html+='<div class="row" style="margin-top:8px"><span class="k">准备清单</span><span></span></div>';
    html+=fr.checks.map(c=>'<div class="row" style="padding-left:14px"><span class="dot '+(c.ok?'ok':'bad')+
      '"></span><span>'+esc(c.label)+'</span></div>').join('');
  }
  if(d.hint&&d.classification!=='ok'){html+='<div class="hint">'+esc(d.hint)+'</div>';}
  const log=(d.log||[]).filter(l=>!/Started server process|Application startup complete|Waiting for application startup/.test(l));
  if(log.length){html+='<div class="sub">日志末尾</div><pre>'+log.map(esc).join('\\n')+'</pre>';}
  panel.innerHTML=html;
  const frEl=document.getElementById('acts');
  if(frEl&&d.logDir){frEl.dataset.logDir=d.logDir;}
}

async function diag(){
  try{ lastDiag=await (await fetch('/api/diagnose',{cache:'no-store'})).json(); }
  catch(e){ lastDiag=null; }
  return lastDiag;
}

async function fail(d){
  if(failShown&&!d) return;
  failShown=true;
  bar.classList.remove('indeterminate');bar.style.display='none';
  stageEl.textContent=d.title||'启动遇到问题';
  metaEl.textContent=d.hint||'';
  metaEl.classList.add('warn');
  if(!detail.open){detail.open=true;}
  if(!document.getElementById('acts')){
    const box=document.createElement('div');box.className='actions';box.id='acts';
    const retry=document.createElement('button');retry.textContent='重试';
    retry.onclick=()=>location.reload();
    const logs=document.createElement('button');logs.textContent='打开日志文件夹';
    logs.onclick=()=>{
      const dir=(lastDiag&&lastDiag.logDir)||'';
      if(!dir) return;
      location.href='file:///'+dir.replace(/\\\\/g,'/');
    };
    box.appendChild(retry);
    box.appendChild(logs);
    document.querySelector('.card').appendChild(box);
  }
}

async function tick(){
  let s=null;
  try{ s=await (await fetch('/api/state',{cache:'no-store'})).json(); }catch(e){}
  if(!s||!s.reachable){
    const waited=Math.round((Date.now()-started)/1000);
    if(!failShown){
      stageEl.textContent='正在启动本地服务…';
      bar.classList.add('indeterminate');bar.style.display='';
      metaEl.classList.remove('warn');
      // Quiet copy on purpose: no countdown, no estimated percentage.
      metaEl.textContent=waited>25?'首次启动会慢一些，正在启动本地服务':'正在启动本地服务…';
      if(waited>=20){ const d=await diag(); if(d&&d.classification!=='ok') await fail(d); }
    }
    if(detail.open){const d=await diag();renderDetail(s,d);}
    return;
  }
  bar.style.display='';
  if(s.status==='running'||s.status==='idle'){
    if(!firstRunning) firstRunning=Date.now();
    bar.classList.remove('indeterminate');
    const p=typeof s.progress==='number'?s.progress:5;
    setProgress(p);
    stageEl.textContent=s.stage||'正在预热…';
    metaEl.classList.remove('warn');
    metaEl.textContent=s.progress_hint||'正在准备教材检索…';
    if(detail.open){const d=await diag();renderDetail(s,d);}
    return;
  }
  if(s.status==='error'){
    // A failed warm-up means retrieval is dead (embedding/rerank service down,
    // broken index). Entering the app now would only surface the error on the
    // first question, so stop here and let the user decide.
    setProgress(100);bar.classList.remove('indeterminate');
    stageEl.textContent='预热失败：'+(s.stage||'检索服务不可用');
    metaEl.textContent=s.error||'检索服务没有就绪；现在进入的话第一次提问会直接报错。';
    metaEl.classList.add('warn');
    if(!errorBoxShown){
      errorBoxShown=true;
      const box=document.createElement('div');
      box.className='actions';
      box.style.cssText='margin-top:14px;display:flex;gap:8px;justify-content:center';
      const retry=document.createElement('button');
      retry.textContent='重试预热';
      retry.onclick=async()=>{
        retry.disabled=true;retry.textContent='正在重试…';
        try{await fetch('/api/warmup-retry',{cache:'no-store'});}catch(e){}
        errorBoxShown=false;
        if(box.parentNode)box.remove();
        retry.disabled=false;
        setTimeout(tick,800);
      };
      const enter=document.createElement('button');
      enter.textContent='仍要进入';
      enter.onclick=()=>enterApp('界面正在加载…');
      box.append(retry,enter);
      document.querySelector('.card').appendChild(box);
    }
    if(detail.open){const d=await diag();renderDetail(s,d);}
    return;
  }
  if(s.status==='ready'||s.status==='skipped'){
    setProgress(100);bar.classList.remove('indeterminate');
    stageEl.textContent='就绪，正在打开界面…';
    // A11: a fresh install keeps the checklist on screen instead of jumping into
    // an app that cannot answer yet. One click goes straight to the settings page.
    if(!setupShown){
      const d=await diag();
      if(d){ d.frontendBase=%FRONTEND%; renderSetup(d); }
      if(setupShown){
        const tip=document.createElement('div');
        tip.style.cssText='margin-top:10px';
        const go=document.createElement('button');go.textContent='先进入界面';
        go.onclick=()=>enterApp();
        tip.appendChild(go);document.querySelector('.card').appendChild(tip);
        return;  // wait for the user instead of auto-jumping
      }
    }
    enterApp('界面正在加载…');
    return;
  }
}

function enterApp(note){
  setProgress(100);bar.classList.remove('indeterminate');
  if(note) metaEl.textContent=note;
  if(done){metaEl.textContent='界面正在加载…';return;}
  done=true;
  const warm=document.createElement('iframe');
  warm.style.cssText='position:fixed;left:-9999px;width:1280px;height:860px;border:0';
  let swapped=false;
  const go=()=>{if(swapped)return;swapped=true;
    stageEl.textContent='正在打开…';location.replace(%FRONTEND%+'/chat');};
  warm.onload=()=>setTimeout(go,250);
  warm.src=%FRONTEND%+'/chat';
  document.body.appendChild(warm);
  setTimeout(go,8000);  // never trap the user on the splash page
}
tick();setInterval(tick,500);
</script></body></html>"""

BADGE_JS = """(function(){
  var done=false, tried=0;
  function poll(){
    if(done) return;
    fetch('http://127.0.0.1:%PORT%/api/state',{cache:'no-store'})
      .then(function(r){return r.json()})
      .then(function(s){
        var el=document.getElementById('__dt_warm');
        if(!s||!s.reachable){tried++;return}
        if(s.status==='ready'||s.status==='skipped'){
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
                with urllib.request.urlopen(request, timeout=3) as response:
                    payload = json.loads(response.read().decode("utf-8") or "{}")
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
                self._json({"ok": False, "error": str(exc)})
                return
            payload["ok"] = True
            self._json(payload)
        elif path.startswith("/brand/"):
            name = path.rsplit("/", 1)[-1]
            asset = BRAND / name
            if name in BRAND_FILES and asset.is_file():
                mime = "image/png" if name.endswith(".png") else "image/x-icon"
                self._send(200, asset.read_bytes(), mime)
            else:
                self._send(404, b"not found", "text/plain; charset=utf-8")
        elif path == "/health":
            self._json({"ok": True})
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
