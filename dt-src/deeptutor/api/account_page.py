"""Self-service account page (served at /account on the backend port)."""

from __future__ import annotations

import json
import os

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

router = APIRouter()

_HTML = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>DeepTutor · 账户设置</title>
<style>
  :root { color-scheme: light dark; }
  * { box-sizing: border-box; }
  body { margin: 0; min-height: 100vh; display: flex; align-items: center; justify-content: center;
         font-family: -apple-system, "Segoe UI", "Microsoft YaHei", sans-serif; background: #f4f5f7; color: #1f2329; }
  .card { width: min(420px, 92vw); background: #fff; border-radius: 16px; padding: 28px 28px 22px;
          box-shadow: 0 8px 32px rgba(20, 24, 40, .10); }
  h1 { font-size: 20px; margin: 0 0 4px; }
  .sub { font-size: 13px; color: #6b7280; margin: 0 0 22px; }
  label { display: block; font-size: 13px; font-weight: 600; margin: 14px 0 6px; }
  input { width: 100%; padding: 10px 12px; font-size: 14px; border: 1px solid #d5d9e0;
          border-radius: 9px; outline: none; background: #fff; color: inherit; }
  input:focus { border-color: #4c8dff; box-shadow: 0 0 0 3px rgba(76,141,255,.15); }
  button { width: 100%; margin-top: 20px; padding: 11px; font-size: 14px; font-weight: 600;
           color: #fff; background: #2f6bff; border: 0; border-radius: 9px; cursor: pointer; }
  button:disabled { opacity: .6; cursor: default; }
  .msg { margin-top: 14px; font-size: 13px; min-height: 18px; }
  .ok { color: #12855b; }
  .err { color: #d03050; }
  .who { font-size: 13px; color: #4b5563; background: #f7f8fa; border-radius: 10px; padding: 10px 12px; }
  .links { margin-top: 18px; font-size: 13px; display: flex; justify-content: space-between; }
  a { color: #2f6bff; text-decoration: none; }
</style>
</head>
<body>
<div class="card">
  <h1>账户设置</h1>
  <p class="sub">修改密码后，其它设备上的登录状态仍然有效。</p>
  <div class="who" id="who">正在读取账户信息…</div>
  <form id="f">
    <label for="cur">当前密码</label>
    <input id="cur" type="password" autocomplete="current-password" required>
    <label for="np">新密码（至少 8 位）</label>
    <input id="np" type="password" autocomplete="new-password" minlength="8" required>
    <label for="cp">确认新密码</label>
    <input id="cp" type="password" autocomplete="new-password" minlength="8" required>
    <button id="btn" type="submit">保存新密码</button>
  </form>
  <div class="msg" id="msg"></div>
  <div class="links"><a id="lnk-home" href="/">返回 DeepTutor</a><a id="lnk-register" href="/register">注册新账号</a></div>
</div>
<script>
const API = location.origin;
// Keep the current scheme and hostname, and use the configured frontend port.
const frontendUrl = new URL(location.origin);
frontendUrl.port = __FRONTEND_PORT__;
const FRONTEND = frontendUrl.origin;
document.getElementById('lnk-home').href = FRONTEND + '/';
document.getElementById('lnk-register').href = FRONTEND + '/register';
const msg = document.getElementById('msg');
function say(t, cls) { msg.textContent = t; msg.className = 'msg ' + (cls || ''); }

fetch(API + '/api/auth/profile', { credentials: 'include' })
  .then(r => r.ok ? r.json() : Promise.reject(r.status))
  .then(u => { document.getElementById('who').textContent = '当前账号：' + u.username + '（' + u.role + '）'; })
  .catch(s => {
    if (s === 401 || s === 403) {
      document.getElementById('who').innerHTML = '未登录，请先 <a href="' + FRONTEND + '/login">登录</a>';
    } else {
      document.getElementById('who').textContent = '无法读取账户信息（HTTP ' + s + '）';
    }
  });

document.getElementById('f').addEventListener('submit', async (e) => {
  e.preventDefault();
  const cur = document.getElementById('cur').value;
  const np = document.getElementById('np').value;
  const cp = document.getElementById('cp').value;
  if (np !== cp) { say('两次输入的新密码不一致', 'err'); return; }
  const btn = document.getElementById('btn');
  btn.disabled = true; say('正在保存…');
  try {
    const r = await fetch(API + '/api/auth/password', {
      method: 'PUT',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ current_password: cur, new_password: np }),
    });
    const data = await r.json().catch(() => ({}));
    if (r.ok) {
      say('密码已更新，下次登录请使用新密码。', 'ok');
      document.getElementById('f').reset();
    } else if (r.status === 401) {
      say('当前密码不正确，或登录已过期（请重新登录）。', 'err');
    } else {
      say(data.detail || ('保存失败（HTTP ' + r.status + '）'), 'err');
    }
  } catch (err) {
    say('网络错误：' + err, 'err');
  } finally {
    btn.disabled = false;
  }
});
</script>
</body>
</html>
"""


@router.get("/account", include_in_schema=False)
async def account_page() -> HTMLResponse:
    from deeptutor.services.config import load_system_settings

    port = int(os.environ.get("FRONTEND_PORT") or load_system_settings()["frontend_port"])
    return HTMLResponse(
        _HTML.replace("__FRONTEND_PORT__", json.dumps(str(port))),
        headers={"Cache-Control": "no-store"},
    )
