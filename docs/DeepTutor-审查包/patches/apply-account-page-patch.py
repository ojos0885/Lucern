"""Add a self-service account page (change password) to the DeepTutor backend.

The packaged Next.js frontend has no password-change UI and its static-file
handling rewrites every ``.html`` request to the app shell, so a plain file in
``deeptutor_web/public`` can never be served.  This patch adds a small FastAPI
router that serves a self-contained page at ``/account`` on the backend port
(8001).  Because cookies are scoped to the host and not to the port, a session
created on the frontend (3782) is accepted here as well.

Idempotent: re-running is a no-op.  Use --check to test, --revert to undo.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

def _home_root() -> Path:
    """Install root: DEEPTUTOR_HOME when set, else the directory above patches/."""
    override = os.environ.get("DEEPTUTOR_HOME")
    return Path(override).resolve() if override else Path(__file__).resolve().parents[1]

SITE = _home_root() / ".venv" / "Lib" / "site-packages"
MAIN = SITE / "deeptutor" / "api" / "main.py"
PAGE = SITE / "deeptutor" / "api" / "account_page.py"

PAGE_SOURCE = '''"""Self-service account page (served at /account on the backend port)."""

from __future__ import annotations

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
  <div class="links"><a href="/">返回 DeepTutor</a><a href="/register">注册新账号</a></div>
</div>
<script>
const API = location.origin;
const msg = document.getElementById('msg');
function say(t, cls) { msg.textContent = t; msg.className = 'msg ' + (cls || ''); }

fetch(API + '/api/auth/profile', { credentials: 'include' })
  .then(r => r.ok ? r.json() : Promise.reject(r.status))
  .then(u => { document.getElementById('who').textContent = '当前账号：' + u.username + '（' + u.role + '）'; })
  .catch(s => {
    if (s === 401 || s === 403) {
      document.getElementById('who').innerHTML = '未登录，请先 <a href="/login">登录</a>';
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
    return HTMLResponse(_HTML, headers={"Cache-Control": "no-store"})
'''

IMPORT_ANCHOR = "app.include_router(auth.router, prefix=\"/api/auth\", tags=[\"auth\"])\n"
IMPORT_LINE = "from deeptutor.api.account_page import router as account_page_router  # noqa: E402\n"
INCLUDE_LINE = "app.include_router(account_page_router, tags=[\"account\"])\n"


def _backup(path: Path) -> Path:
    bak = path.with_suffix(path.suffix + ".orig")
    if not bak.exists():
        shutil.copy2(path, bak)
    return bak


def apply() -> bool:
    changed = False
    if not PAGE.exists():
        PAGE.write_text(PAGE_SOURCE, encoding="utf-8")
        changed = True

    text = MAIN.read_text(encoding="utf-8")
    if INCLUDE_LINE in text:
        return changed

    if IMPORT_ANCHOR not in text:
        raise SystemExit("anchor not found in main.py")

    _backup(MAIN)
    text = text.replace(
        IMPORT_ANCHOR,
        IMPORT_ANCHOR + IMPORT_LINE + INCLUDE_LINE,
        1,
    )
    MAIN.write_text(text, encoding="utf-8")
    return True


def revert() -> None:
    """Undo both halves: the generated module and the import wiring in main.py.

    Restoring main.py from its backup alone would leave a dead router on disk and
    a revert that looks clean but is not; deleting the module alone leaves an
    import that crashes the backend on boot.
    """
    bak = MAIN.with_suffix(MAIN.suffix + ".orig")
    if bak.exists():
        shutil.copy2(bak, MAIN)
        print(f"restored {MAIN}")
    else:
        text = MAIN.read_text(encoding="utf-8")
        if INCLUDE_LINE in text:
            text = text.replace(INCLUDE_LINE, "", 1).replace(IMPORT_LINE, "", 1)
            MAIN.write_text(text, encoding="utf-8")
            print(f"removed account router wiring from {MAIN}")
    if PAGE.exists():
        PAGE.unlink()
        print(f"removed {PAGE}")


def main() -> None:
    if "--revert" in sys.argv:
        revert()
        return
    if "--check" in sys.argv:
        applied = PAGE.exists() and INCLUDE_LINE in MAIN.read_text(encoding="utf-8")
        print("applied" if applied else "not applied")
        return
    changed = apply()
    print("applied" if changed else "already applied")


if __name__ == "__main__":
    main()