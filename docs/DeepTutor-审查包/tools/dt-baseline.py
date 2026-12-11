#!/usr/bin/env python
"""P0-1：把「现在跑的到底是哪一版」固化成一个文件。

为什么需要：本机不是「pip install 一个干净的 1.6.15」，而是 1.6.15 + 20 个文本锚点补丁
+ 两个自建服务（local-embed / desktop 启动器）+ 一批数据迁移。出问题时第一句话永远是
「你到底是哪一版」，没有基线就只能靠回忆。

产出 `baseline-<YYYYMMDD-HHMM>.md`，内容全部是**当场执行命令得到的结果**，不是抄的：

  1. deeptutor / python / node / torch / 关键包的版本
  2. 站点包目录的指纹（文件数 + 汇总 sha256），用于判断「有没有人偷偷改过」
  3. 每个补丁脚本的 `--check` 结果（applied / missing / unclear / error）
  4. 数据侧指纹：settings 文件数、知识库与版本、数据库行数
  5. 服务与端口、开机自启项、桌面客户端形态
  6. 与上一份基线的差异（如果存在旧文件）

用法：

    python tools/dt-baseline.py                 # 写 baseline-<时间>.md
    python tools/dt-baseline.py --label before-t1
    python tools/dt-baseline.py --check          # 只打印摘要，不写文件（给 CI/脚本用）
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import socket
import sqlite3
import subprocess
import sys
from datetime import datetime
from pathlib import Path

def home_root(arg: str | None) -> Path:
    if arg:
        return Path(arg).resolve()
    env = os.environ.get("DEEPTUTOR_HOME")
    if env:
        return Path(env).resolve()
    return Path(__file__).resolve().parents[1]


def run(cmd: list[str], cwd: Path | None = None) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, cwd=str(cwd) if cwd else None, capture_output=True, text=True, timeout=120)
        out = (p.stdout or "") + (p.stderr or "")
        return p.returncode, out.strip()
    except Exception as e:  # noqa: BLE001
        return 99, f"{type(e).__name__}: {e}"


def pkg_version(python: Path, name: str) -> str:
    code, out = run([str(python), "-c", f"import importlib.metadata as m; print(m.version('{name}'))"])
    return out if code == 0 else "not-installed"


def tree_fingerprint(root: Path, suffixes: tuple[str, ...] | None = None, limit: int = 200000) -> tuple[int, str]:
    """文件数 + 汇总 sha256（按路径排序后串起来再哈希），用来发现「悄悄被改过」。"""
    if not root.exists():
        return 0, "-"
    h = hashlib.sha256()
    count = 0
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        if suffixes and p.suffix not in suffixes:
            continue
        if "__pycache__" in p.parts:
            continue
        count += 1
        if count > limit:
            break
        h.update(p.relative_to(root).as_posix().encode())
        try:
            h.update(hashlib.sha256(p.read_bytes()).digest())
        except OSError:
            h.update(b"<unreadable>")
    return count, h.hexdigest()[:16]


def ports_listening(ports: list[int]) -> dict[int, int]:
    """返回 {端口: pid}，读不到 pid 时记 0。"""
    found: dict[int, int] = {}
    for port in ports:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.2)
            if s.connect_ex(("127.0.0.1", port)) != 0:
                continue
        pid = 0
        if sys.platform == "win32":
            code, out = run(["netstat", "-ano", "-p", "tcp"])
            for line in out.splitlines():
                if f":{port} " in line and "LISTENING" in line:
                    parts = line.split()
                    if parts and parts[-1].isdigit():
                        pid = int(parts[-1])
                        break
        found[port] = pid
    return found


def patch_status(python: Path, home: Path) -> list[tuple[str, str, str]]:
    """跑每个 apply-*.py 的 --check，收集 (脚本名, 状态, 细节)。"""
    rows: list[tuple[str, str, str]] = []
    for script in sorted((home / "patches").glob("apply-*.py")):
        cmd = [str(python), str(script), "--check"]
        if "--home" in script.read_text(encoding="utf-8", errors="ignore"):
            cmd += ["--home", str(home)]
        code, out = run(cmd, cwd=home)
        tail = " / ".join(line.strip() for line in out.splitlines()[-2:])[:160] if out else ""
        if re.search(r"already patched|\bapplied\b", out, re.I) and code == 0:
            status = "applied"
        elif re.search(r"\bnot applied\b|\bmissing\b|\bwould update [1-9]", out, re.I):
            status = "missing"
        elif re.search(r"\bunclear\b|\bunknown\b", out, re.I):
            status = "unclear"
        elif code != 0:
            status = f"error({code})"
        else:
            status = "unknown"
        rows.append((script.name, status, tail))
    return rows


def db_counts(path: Path) -> dict[str, int]:
    if not path.exists():
        return {}
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            names = [
                r[0]
                for r in con.execute(
                    "select name from sqlite_master where type='table' and name not like 'sqlite_%'"
                )
            ]
            out = {}
            for n in names:
                try:
                    out[n] = con.execute(f'select count(*) from "{n}"').fetchone()[0]
                except sqlite3.Error:
                    out[n] = -1
            return out
        finally:
            con.close()
    except sqlite3.Error:
        return {"__error__": -1}


def kb_state(home: Path) -> list[tuple[str, int, str]]:
    cfg = home / "data/knowledge_bases/kb_config.json"
    if not cfg.exists():
        return []
    try:
        data = json.loads(cfg.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return []
    out = []
    for name, meta in (data.get("knowledge_bases") or {}).items():
        base = home / "data/knowledge_bases" / name
        versions = sorted(base.glob("version-*")) if base.exists() else []
        provider = meta.get("rag_provider") or "?"
        out.append((name, len(versions), provider))
    return out


def startup_items() -> list[str]:
    appdata = os.environ.get("APPDATA")
    if not appdata:
        return []
    d = Path(appdata) / "Microsoft/Windows/Start Menu/Programs/Startup"
    if not d.exists():
        return []
    return sorted(p.name for p in d.iterdir())


def main() -> int:
    ap = argparse.ArgumentParser(description="DeepTutor baseline snapshot (P0-1)")
    ap.add_argument("--home")
    ap.add_argument("--label", default="", help="附加到文件名，便于标记里程碑（如 before-t1）")
    ap.add_argument("--out", help="输出目录（默认 <home>/baselines）")
    ap.add_argument("--check", action="store_true", help="只打印摘要，不写文件")
    args = ap.parse_args()

    home = home_root(args.home)
    python = home / ".venv/Scripts/python.exe"
    if not python.exists():
        python = Path(sys.executable)
    site = home / ".venv/Lib/site-packages"
    data = home / "data"

    now = datetime.now()
    stamp = now.strftime("%Y%m%d-%H%M")
    out_dir = Path(args.out).resolve() if args.out else home / "baselines"

    versions = {
        "deeptutor": pkg_version(python, "deeptutor"),
        "torch": pkg_version(python, "torch"),
        "sentence-transformers": pkg_version(python, "sentence-transformers"),
        "transformers": pkg_version(python, "transformers"),
        "llama-index": pkg_version(python, "llama-index"),
        "mineru": pkg_version(python, "mineru"),
        "faiss-cpu": pkg_version(python, "faiss-cpu"),
        "fastapi": pkg_version(python, "fastapi"),
        "httpx": pkg_version(python, "httpx"),
    }
    node_ver = "not-installed"
    node_exe = home / "node/node.exe"
    if node_exe.exists():
        code, out = run([str(node_exe), "--version"])
        node_ver = out if code == 0 else "error"

    site_count, site_fp = tree_fingerprint(site, suffixes=(".py",))
    patches = patch_status(python, home)
    applied = [p for p in patches if p[1] == "applied"]
    not_applied = [p for p in patches if p[1] != "applied"]

    dbs = {
        "user/chat_history.db": db_counts(data / "user/chat_history.db"),
        "user/usage.sqlite3": db_counts(data / "user/usage.sqlite3"),
    }
    kbs = kb_state(home)
    settings_count = len(list((data / "user/settings").glob("*"))) if (data / "user/settings").exists() else 0

    ports = ports_listening([8001, 3782, 8099, 8123])
    startup = startup_items()
    prev = sorted(out_dir.glob("baseline-*.md")) if out_dir.exists() else []

    summary = {
        "when": now.isoformat(timespec="seconds"),
        "deeptutor": versions["deeptutor"],
        "patches_applied": f"{len(applied)}/{len(patches)}",
        "site_py_files": site_count,
        "site_fingerprint": site_fp,
        "ports": ports,
        "knowledge_bases": len(kbs),
    }

    if args.check:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        if not_applied:
            print("\n未打上的补丁：")
            for name, status, tail in not_applied:
                print(f"  - {name}: {status}  {tail}")
        return 0 if not not_applied else 1

    lines: list[str] = []
    lines.append(f"# DeepTutor 基线快照 {stamp}{(' · ' + args.label) if args.label else ''}\n")
    lines.append(f"生成时间：{now.strftime('%Y-%m-%d %H:%M:%S')}　主机：{platform.node()}　系统：{platform.platform()}\n")
    lines.append("> 本文件由 `tools/dt-baseline.py` 当场采集，不是手写。改动前后各存一份，用来回答「跑的是哪一版」。\n")

    lines.append("\n## 1. 版本\n")
    lines.append("| 组件 | 版本 |\n|---|---|")
    for k, v in versions.items():
        lines.append(f"| {k} | `{v}` |")
    lines.append(f"| node | `{node_ver}` |")
    lines.append(f"| python | `{platform.python_version()}` |")
    lines.append(f"| 安装根 | `{home}` |")

    lines.append("\n## 2. 站点包指纹\n")
    lines.append(f"- `.venv/Lib/site-packages` 下 `.py` 文件 **{site_count}** 个")
    lines.append(f"- 汇总 sha256（前 16 位）：`{site_fp}`")
    lines.append("- 含义：与另一份基线比对这一行，就能判断「有没有人改过站点包」；补丁升级后它必然变化。")

    lines.append("\n## 3. 补丁状态（每个脚本 `--check`）\n")
    lines.append(f"统计：**{len(applied)}/{len(patches)} applied**\n")
    lines.append("| 脚本 | 状态 | 输出末行 |\n|---|---|---|")
    for name, status, tail in patches:
        mark = "✅" if status == "applied" else "❌"
        lines.append(f"| `{name}` | {mark} {status} | {tail.replace('|', '/')} |")

    lines.append("\n## 4. 数据侧\n")
    lines.append(f"- `data/user/settings/` 文件数：**{settings_count}**")
    lines.append(f"- 知识库 **{len(kbs)}** 个：")
    for name, versions_n, provider in kbs:
        lines.append(f"  - `{name}`：{versions_n} 个 version，provider `{provider}`")
    lines.append("")
    for rel, counts in dbs.items():
        if not counts:
            lines.append(f"- `{rel}`：不存在")
            continue
        top = ", ".join(f"{t}={n}" for t, n in sorted(counts.items()) if n)
        lines.append(f"- `{rel}`：{top or '（空）'}")

    lines.append("\n## 5. 运行时\n")
    if ports:
        lines.append("| 端口 | PID |\n|---|---|")
        for port, pid in sorted(ports.items()):
            lines.append(f"| {port} | {pid} |")
    else:
        lines.append("- 没有服务在监听")
    lines.append(f"- 开机自启项：{', '.join(startup) if startup else '（无）'}")
    lines.append(f"- 桌面客户端：{'Electron 代码在 desktop/，实际窗口走 Edge --app 回退' if (home / 'desktop/main.js').exists() else '未配置'}")

    if prev:
        lines.append("\n## 6. 与上一份基线的差异\n")
        lines.append(f"上一份：`{prev[-1].name}`")
        lines.append("\n差异需要人工比对（本脚本不解析历史文件），重点看：站点包指纹、补丁数、知识库版本数。")

    text = "\n".join(lines) + "\n"

    if args.check:
        pass
    out_dir.mkdir(parents=True, exist_ok=True)
    label = f"-{args.label}" if args.label else ""
    path = out_dir / f"baseline-{stamp}{label}.md"
    path.write_text(text, encoding="utf-8")
    print(f"wrote {path}")
    print(f"  deeptutor {versions['deeptutor']} | patches {len(applied)}/{len(patches)} | site .py {site_count}")
    if not_applied:
        print("  未 applied：")
        for name, status, tail in not_applied:
            print(f"    - {name}: {status}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
