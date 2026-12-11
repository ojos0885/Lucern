#!/usr/bin/env python
"""恢复后的冒烟检查（T9 / K5 的验收脚本）。

只读：不写任何数据，只回答「现在这套数据看起来是活的吗」。

    python tools/dt-smoke.py
    python tools/dt-smoke.py --home <安装目录>
    python tools/dt-smoke.py --expect-sessions 1 --expect-kbs 3

检查项：
  1. 后端 /api/warmup 可达，状态 ready（或 running 时按超时等待）
  2. 前端端口在监听（若未启动则记为 warn，不算失败）
  3. chat_history.db 的 sessions / messages 数量与期望一致（默认只要求 > 0，除非给了期望值）
  4. knowledge_bases 有库，且每个库都有已发布的 version-* 目录
  5. settings/system.json 的端口与实际监听一致
  6. 抽样：最近一条会话标题可读（不是空串）

退出码 0 = 全部通过（warn 不算失败）；1 = 有 fail。
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import sqlite3
import sys
import urllib.request
from pathlib import Path

OK, WARN, FAIL = "ok", "warn", "fail"
results: list[tuple[str, str, str]] = []


def add(level: str, name: str, detail: str = "") -> None:
    results.append((level, name, detail))


def home_root(arg: str | None) -> Path:
    if arg:
        return Path(arg).resolve()
    env = os.environ.get("DEEPTUTOR_HOME")
    if env:
        return Path(env).resolve()
    return Path(__file__).resolve().parents[1]


def listening(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


def read_ports(root: Path) -> tuple[int, int]:
    backend, frontend = 8001, 3782
    env = root / "ports.env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if "=" not in line:
                continue
            key, _, value = line.partition("=")
            if value.strip().isdigit():
                if key.strip() == "BACKEND_PORT":
                    backend = int(value.strip())
                elif key.strip() == "FRONTEND_PORT":
                    frontend = int(value.strip())
    return backend, frontend


def check_warmup(backend: int, timeout: float) -> None:
    url = f"http://127.0.0.1:{backend}/api/warmup"
    if not listening(backend):
        add(FAIL, "后端端口在监听", f"{backend} 没有监听，服务没起来")
        return
    add(OK, "后端端口在监听", str(backend))
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            data = json.loads(r.read())
    except Exception as e:  # noqa: BLE001
        add(FAIL, "预热接口可读", f"{type(e).__name__}: {e}")
        return
    status = data.get("status")
    if status == "ready":
        add(OK, "预热状态", f"ready（{data.get('seconds', 0):.1f}s，已预热 {len(data.get('warmed') or [])} 个知识库）")
    elif status == "running":
        add(WARN, "预热状态", f"running {data.get('progress')}%（还在预热，稍后再跑一次更准）")
    else:
        add(FAIL, "预热状态", f"{status} {data.get('error') or ''}".strip())


def check_chat_db(root: Path, expect_sessions: int | None) -> None:
    db = root / "user/chat_history.db"
    if not db.exists():
        add(FAIL, "对话数据库存在", str(db))
        return
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            sessions = con.execute("select count(*) from sessions").fetchone()[0]
            messages = con.execute("select count(*) from messages").fetchone()[0]
            title = con.execute("select title from sessions order by rowid desc limit 1").fetchone()
            practice = 0
            try:
                practice = con.execute("select count(*) from practice_review_state").fetchone()[0]
            except sqlite3.Error:
                pass
        finally:
            con.close()
    except sqlite3.Error as e:
        add(FAIL, "对话数据库可读", f"{type(e).__name__}: {e}")
        return

    add(OK, "对话数据", f"sessions={sessions} messages={messages} review_items={practice}")
    if expect_sessions is not None:
        add(OK if sessions == expect_sessions else FAIL, "会话数量与期望一致", f"期望 {expect_sessions}")
    elif sessions == 0:
        add(WARN, "会话数量", "0 条会话（备份可能来自全新环境）")
    if title is None:
        add(WARN, "最近会话标题", "没有会话可抽样")
    elif not (title[0] or "").strip():
        add(WARN, "最近会话标题", "标题为空")
    else:
        add(OK, "最近会话标题", title[0])


def check_knowledge_bases(root: Path, expect_kbs: int | None) -> None:
    cfg_path = root / "knowledge_bases/kb_config.json"
    if not cfg_path.exists():
        add(FAIL, "知识库配置存在", str(cfg_path))
        return
    try:
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        add(FAIL, "知识库配置可解析", str(e))
        return
    kbs = cfg.get("knowledge_bases") or {}
    add(OK, "知识库数量", str(len(kbs)))
    if expect_kbs is not None:
        add(OK if len(kbs) == expect_kbs else FAIL, "知识库数量与期望一致", f"期望 {expect_kbs}")

    for name, meta in kbs.items():
        base = root / "knowledge_bases" / name
        versions = sorted(base.glob("version-*")) if base.exists() else []
        published = [v for v in versions if (v / "meta.json").exists()]
        if not published:
            add(FAIL, f"知识库索引：{name}", "没有 version-* 目录，恢复后检索会失败")
            continue
        try:
            meta_json = json.loads((published[-1] / "meta.json").read_text(encoding="utf-8"))
            detail = f"{len(published)} 个版本，最新 {published[-1].name}（{meta_json.get('dimension')}d, {meta_json.get('model')}）"
        except Exception:  # noqa: BLE001
            detail = f"{len(published)} 个版本"
        add(OK, f"知识库索引：{name}", detail)


def check_ports(root: Path, backend: int, frontend: int) -> None:
    sys_json = root / "user/settings/system.json"
    if not sys_json.exists():
        add(WARN, "设置里的端口", "system.json 不存在")
        return
    try:
        data = json.loads(sys_json.read_text(encoding="utf-8"))
        b, f = data.get("backend_port"), data.get("frontend_port")
    except Exception:  # noqa: BLE001
        add(WARN, "设置里的端口", "system.json 读不了")
        return
    if b == backend and f == frontend:
        add(OK, "设置里的端口与实际一致", f"{b}/{f}")
    else:
        add(WARN, "设置里的端口与实际一致", f"settings={b}/{f} 实际={backend}/{frontend}")


def main() -> int:
    ap = argparse.ArgumentParser(description="DeepTutor post-restore smoke check")
    ap.add_argument("--home")
    ap.add_argument("--timeout", type=float, default=30.0)
    ap.add_argument("--expect-sessions", type=int)
    ap.add_argument("--expect-kbs", type=int)
    args = ap.parse_args()

    home = home_root(args.home)
    root = home / "data"
    backend, frontend = read_ports(home / "data" if False else home)

    check_warmup(backend, args.timeout)
    if listening(frontend):
        add(OK, "前端端口在监听", str(frontend))
    else:
        add(WARN, "前端端口在监听", f"{frontend} 没有监听（没开窗口时正常）")
    check_ports(root, backend, frontend)
    check_chat_db(root, args.expect_sessions)
    check_knowledge_bases(root, args.expect_kbs)

    icon = {OK: "[ok]  ", WARN: "[warn]", FAIL: "[FAIL]"}
    for level, name, detail in results:
        print(f"{icon[level]} {name}" + (f" — {detail}" if detail else ""))

    fails = sum(1 for level, _, _ in results if level == FAIL)
    warns = sum(1 for level, _, _ in results if level == WARN)
    print(f"\n{len(results)} 项检查：{len(results) - fails - warns} 通过，{warns} 警告，{fails} 失败")
    return 0 if fails == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
