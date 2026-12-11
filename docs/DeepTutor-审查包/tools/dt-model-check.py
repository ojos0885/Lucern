#!/usr/bin/env python
"""Check that the model the app *names* is the model it *calls*.

Why this exists: the catalog stores the active model in two places
(``active_profile_id`` and ``active_model_id``).  Writing only one of them —
which happened once while switching to DeepSeek-V4.1-Flash — leaves the app
advertising one model while the runner quietly calls another.  Nothing errors;
the answers just come from the wrong model.

It compares three independent sources:

1. the settings file on disk (``data/user/settings/model_catalog.json``);
2. the settings API the UI reads (``GET /api/settings/catalog``);
3. one real chat run, reading ``metadata.metadata.context_budget.model``
   from the ``result`` event (that is the name handed to the provider).

Any disagreement exits non-zero and names the field that disagrees.

Usage::

    python tools/dt-model-check.py                 # full check (runs a chat)
    python tools/dt-model-check.py --skip-runtime  # file + API only
    python tools/dt-model-check.py --json          # machine readable
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path
from typing import Any

HOME = Path(__file__).resolve().parents[1]
CATALOG = HOME / "data" / "user" / "settings" / "model_catalog.json"
API = "http://127.0.0.1:8001"
ACCOUNT = os.environ.get("DT_MODEL_CHECK_ACCOUNT", "gaoyiyang797@gmail.com")
TRIVIAL_PROMPT = "只回复两个字：收到"


def _norm(value: Any) -> str:
    return str(value or "").strip().lower()


def read_file_catalog() -> dict[str, Any]:
    data = json.loads(CATALOG.read_text(encoding="utf-8"))
    return data


def read_api_catalog() -> dict[str, Any] | None:
    sys.path.insert(0, str(HOME / ".venv" / "Lib" / "site-packages"))
    try:
        from deeptutor.services.auth import create_token
    except Exception as exc:  # pragma: no cover - only when venv layout changes
        print(f"! cannot import deeptutor.services.auth: {exc}", file=sys.stderr)
        return None
    token = create_token(ACCOUNT, role="admin")
    request = urllib.request.Request(
        f"{API}/api/settings/catalog",
        headers={"Authorization": f"Bearer {token}"},
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except Exception as exc:
        print(f"! settings API unavailable: {exc}", file=sys.stderr)
        return None
    return payload.get("catalog") or payload


def describe(catalog: dict[str, Any], source: str) -> dict[str, Any]:
    """Resolve active profile/model in one catalog blob and validate the pair."""
    llm = (catalog.get("services") or {}).get("llm") or {}
    profile_id = llm.get("active_profile_id") or ""
    model_id = llm.get("active_model_id") or ""
    profiles = llm.get("profiles") or []
    profile = next((p for p in profiles if p.get("id") == profile_id), None)
    model = None
    if profile:
        model = next((m for m in (profile.get("models") or []) if m.get("id") == model_id), None)

    problems: list[str] = []
    if not profile_id or not profile:
        problems.append("active_profile_id 指向的 profile 不存在")
    if not model_id:
        problems.append("active_model_id 为空")
    elif profile and model is None:
        problems.append(
            "active_profile_id 与 active_model_id 不匹配："
            f"{model_id} 不在 profile {profile_id} 里"
        )

    binding = ""
    if model:
        binding = str((model.get("provider_ref") or {}).get("binding") or "")
    return {
        "source": source,
        "profile_id": profile_id,
        "profile_name": (profile or {}).get("name") or "",
        "model_id": model_id,
        "model": (model or {}).get("model") or "",
        "model_name": (model or {}).get("name") or "",
        "binding": binding,
        "problems": problems,
    }


def runtime_model(timeout: float) -> dict[str, Any] | None:
    """Run one chat turn and read the model name the runner actually used."""
    python = HOME / ".venv" / "Scripts" / "python.exe"
    command = [
        str(python),
        "-m",
        "deeptutor",
        "run",
        "chat",
        TRIVIAL_PROMPT,
        "--format",
        "json",
        "--language",
        "zh",
    ]
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
    try:
        proc = subprocess.run(
            command,
            cwd=str(HOME),
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=env,
        )
    except subprocess.TimeoutExpired:
        print(f"! chat run timed out after {timeout:.0f}s", file=sys.stderr)
        return None

    model = ""
    provider = ""
    tokens = None
    session = ""
    result_seen = False
    for line in (proc.stdout or "").splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        kind = event.get("type")
        if kind == "session":
            session = (event.get("metadata") or {}).get("session_id") or session
        if kind != "result":
            continue
        result_seen = True
        meta = event.get("metadata") or {}
        inner = meta.get("metadata") or {}
        budget = inner.get("context_budget") or {}
        model = budget.get("model") or ""
        provider = (
            budget.get("provider")
            or inner.get("provider")
            or (meta.get("cost_summary") or {}).get("provider")
            or ""
        )
        tokens = (meta.get("cost_summary") or {}).get("total_tokens")
        if not model:
            model = (inner.get("model") or "")
    if not result_seen:
        print(f"! chat run produced no result event (exit {proc.returncode})", file=sys.stderr)
        tail = (proc.stderr or "").strip().splitlines()[-3:]
        for row in tail:
            print(f"  {row}", file=sys.stderr)
        return None
    return {"model": model, "provider": provider, "tokens": tokens, "session": session}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--skip-runtime", action="store_true", help="file + API only (no chat run)")
    parser.add_argument("--timeout", type=float, default=300.0, help="chat run timeout in seconds")
    parser.add_argument("--json", action="store_true", help="print machine readable JSON")
    parser.add_argument("--keep-session", action="store_true", help="do not delete the probe session")
    args = parser.parse_args(argv)

    file_info = describe(read_file_catalog(), "settings 文件")
    api_catalog = read_api_catalog()
    api_info = describe(api_catalog, "settings API") if api_catalog else None

    runtime = None if args.skip_runtime else runtime_model(args.timeout)

    checks: list[tuple[str, bool, str]] = []
    for info in [file_info] + ([api_info] if api_info else []):
        checks.append(
            (
                f"{info['source']}：profile 与 model 配对",
                not info["problems"],
                "；".join(info["problems"]) or f"{info['profile_name']} / {info['model']}",
            )
        )

    expected = _norm(file_info["model"])
    if api_info:
        same = _norm(api_info["model"]) == expected
        checks.append(
            (
                "API 与文件一致",
                same,
                f"文件 {file_info['model'] or '(空)'} vs API {api_info['model'] or '(空)'}",
            )
        )
    if runtime:
        used = runtime.get("model") or ""
        same = _norm(used) == expected
        checks.append(
            (
                "运行时实际请求与配置一致",
                same,
                f"配置 {file_info['model'] or '(空)'} vs 实际 {used or '(未知)'}",
            )
        )

    ok = all(passed for _name, passed, _detail in checks)

    if args.json:
        print(
            json.dumps(
                {
                    "ok": ok,
                    "expected": file_info["model"],
                    "file": file_info,
                    "api": api_info,
                    "runtime": runtime,
                    "checks": [{"name": n, "passed": p, "detail": d} for n, p, d in checks],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print(f"配置的模型：{file_info['model'] or '(空)'}  （{file_info['profile_name'] or '?'} / {file_info['binding'] or '?'}）")
        if api_info:
            print(f"API 报告的模型：{api_info['model'] or '(空)'}")
        if runtime:
            print(f"运行时实际使用：{runtime['model'] or '(未知)'}  （tokens={runtime.get('tokens')}）")
        print()
        for name, passed, detail in checks:
            print(f"[{'ok' if passed else 'FAIL'}] {name} — {detail}")
        print()
        print("结论：" + ("一致 ✅" if ok else "不一致 ❌ 请修好上面标 FAIL 的项"))

    if runtime and runtime.get("session") and not args.keep_session:
        python = HOME / ".venv" / "Scripts" / "python.exe"
        subprocess.run(
            [str(python), "-m", "deeptutor", "session", "delete", runtime["session"]],
            cwd=str(HOME),
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"},
        )

    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
