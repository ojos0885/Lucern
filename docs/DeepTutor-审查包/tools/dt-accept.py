#!/usr/bin/env python3
"""P0-4 固定验收：按 dt-accept-cases.json 逐条提问，比对答案要点与教材页码。

用法：
    python tools/dt-accept.py                 # 跑全部 20 条
    python tools/dt-accept.py --only A01,A05  # 只跑指定题
    python tools/dt-accept.py --dry-run       # 只打印将要问的问题
    python tools/dt-accept.py --report out.md # 报告路径（默认 backups/acceptance-<ts>.md）

判分规则（刻意宽松，只抓「有没有答到点子上」）：
  * keywords：每个 case 给若干候选写法（含 LaTeX 与纯文本），归一化后命中任意一个即算通过。
  * page：答案或工具结果里出现该印刷页码（`p.57`、`57 页`、`第 57 页`、`page 57` 等）即算命中。
  * 退出码：全部通过为 0，有失败为 1。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HOME = Path(__file__).resolve().parents[1]
CASES_PATH = HOME / "tools" / "dt-accept-cases.json"
PYTHON = HOME / ".venv" / "Scripts" / "python.exe"
if not PYTHON.exists():  # 非 Windows 或自定义环境
    PYTHON = Path(sys.executable)


def normalize(text: str) -> str:
    """把答案归一化，消除 LaTeX / 全角 / 空格差异。"""
    out = text
    out = out.replace("\\left", "").replace("\\right", "")
    out = re.sub(r"\\[dt]?frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}", r"\1/\2", out)
    out = re.sub(r"\\sqrt\s*\{([^{}]*)\}", r"√\1", out)
    out = re.sub(r"\\(sin|cos|tan|ln|log|exp|arctan|pi|theta|lambda)", r"\1", out)
    out = out.replace("^{", "^").replace("}", "").replace("{", "")
    out = out.replace("$", "").replace("\\", "")
    out = out.replace("−", "-").replace("–", "-").replace("—", "-")
    out = out.replace("²", "^2").replace("³", "^3")
    out = out.replace("⁴", "^4").replace("⁵", "^5").replace("⁶", "^6")
    out = out.replace("⁷", "^7").replace("⁸", "^8").replace("⁹", "^9")
    out = out.replace("√", "sqrt")
    out = out.replace("π", "pi").replace("²", "^2")
    out = out.replace("（", "(").replace("）", ")")
    out = out.replace("，", ",").replace("。", ".")
    out = re.sub(r"\s+", "", out)
    return out.lower()


def page_hit(text: str, page: int, *, offset: int | None = None) -> bool:
    pages = [page]
    if offset:
        # 页号差，不是索引差：印刷 92 是 PDF 第 105 页（105 − 13 = 92）。
        # 以前这里写 12，等于只认 PDF 索引 104（0-based）；模型与阅读器引用的
        # 都是页号，判分因此对不上真实引用。默认 13（与前端
        # CitationSources 的 PRINTED_PAGE_OFFSET 一致）。
        pages.append(page + offset)
    for candidate in pages:
        patterns = [
            rf"p\.?\s*{candidate}\b",
            rf"第\s*{candidate}\s*页",
            rf"{candidate}\s*页",
            rf"page\s*{candidate}\b",
            rf"p{candidate}\b",
            # The model usually writes "印刷页码 99（对应 PDF 第 112 页）" or
            # "印刷页 209", never the bare "第 99 页" the first draft expected.
            rf"(?:页码|印刷页码|印刷页|page\s*label)\s*[:：]?\s*{candidate}\b",
            rf"{candidate}\s*[（(]",
        ]
        for pat in patterns:
            if re.search(pat, text, re.IGNORECASE):
                return True
    return False


def query_for(case: dict) -> str:
    """Ask the way a student looks a problem up: number first, then solve.

    Naming the section and problem number lets the llamaindex pipeline take its
    structural `exercise_lookup` path instead of plain top-k retrieval; that
    path is what knows the exercise sits on printed page 92 of this book.
    """
    return (
        f"Strang《Calculus》Third Edition 的 §{case['section']} 习题第 {case['problem']} 题"
        f"在教材第几页？请先给出它所在的印刷页码并复述原题，再完整解答。\n\n"
        f"题目条件：{case['condition']}"
    )


def _attempt(case: dict, *, kb: str, language: str, timeout: int) -> tuple[str, str, int]:
    cmd = [
        str(PYTHON),
        "-m",
        "deeptutor",
        "run",
        "chat",
        query_for(case),
        "--kb",
        kb,
        "--language",
        language,
        "--format",
        "json",
    ]
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(HOME),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=env,
        )
        return proc.stdout, proc.stderr, proc.returncode
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout or ""
        if isinstance(stdout, bytes):
            stdout = stdout.decode("utf-8", "replace")
        return stdout, f"timeout after {timeout}s", -1


RATE_LIMIT_HINTS = ("429", "rate limit", "System is too busy")


def _parse(stdout: str) -> tuple[str, list[str], str]:
    answer = ""
    tools: list[str] = []
    session_id = ""
    for line in stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        etype = event.get("type")
        if etype == "session" and not session_id:
            session_id = event.get("session_id") or ""
        if etype == "result":
            meta = event.get("metadata") or {}
            answer = meta.get("response") or meta.get("content") or answer
        elif etype in {"tool_call", "tool_result", "tool"}:
            tools.append(json.dumps(event.get("metadata") or {}, ensure_ascii=False))
    return answer, tools, session_id


def run_case(
    case: dict,
    *,
    kb: str,
    language: str,
    timeout: int,
    page_offset: int | None = None,
    retries: int = 2,
    retry_wait: int = 25,
) -> dict:
    """One case, with retries for provider 429s ("System is too busy now")."""
    started = time.time()
    attempts = 0
    while True:
        attempts += 1
        stdout, stderr, code = _attempt(case, kb=kb, language=language, timeout=timeout)
        answer, tools, session_id = _parse(stdout)
        limited = any(hint.lower() in (stderr or "").lower() for hint in RATE_LIMIT_HINTS)
        empty_429 = code == 0 and not answer.strip() and limited
        if (limited or empty_429) and attempts <= retries:
            print(f"    rate limited (attempt {attempts}); waiting {retry_wait}s", flush=True)
            time.sleep(retry_wait)
            continue
        break

    blob = answer + chr(10) + chr(10).join(tools)
    norm_answer = normalize(blob)
    hit_keywords = [
        kw for kw in case["keywords"] if normalize(kw) and normalize(kw) in norm_answer
    ]
    keyword_ok = bool(hit_keywords)
    page_ok = (
        page_hit(blob, case["page"], offset=page_offset)
        if case.get("page_must_hit", True)
        else None
    )

    return {
        "id": case["id"],
        "section": case["section"],
        "page": case["page"],
        "problem": case["problem"],
        "session_id": session_id,
        "elapsed_s": round(time.time() - started, 1),
        "attempts": attempts,
        "exit_code": code,
        "keyword_ok": keyword_ok,
        "keyword_hit": hit_keywords,
        "page_ok": page_ok,
        "passed": bool(keyword_ok and (page_ok is not False) and code == 0),
        "answer": answer.strip()[:4000],
        "stderr": (stderr or "").strip()[:800],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="DeepTutor P0-4 acceptance runner")
    parser.add_argument("--cases", default=str(CASES_PATH))
    parser.add_argument("--only", default="", help="逗号分隔的 case id，如 A01,A05")
    parser.add_argument("--kb", default="", help="覆盖教材知识库名")
    parser.add_argument("--language", default="zh")
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--retries", type=int, default=2, help="遇到 429 时的重试次数")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--report", default="")
    parser.add_argument(
        "--keep-sessions",
        action="store_true",
        help="保留验收产生的会话（默认跑完把它们软删除到回收站）",
    )
    args = parser.parse_args()

    data = json.loads(Path(args.cases).read_text(encoding="utf-8"))
    kb = args.kb or data["textbook"]["kb"]
    page_offset = data["textbook"].get("page_offset")
    cases = data["cases"]
    if args.only:
        wanted = {item.strip() for item in args.only.split(",") if item.strip()}
        cases = [case for case in cases if case["id"] in wanted]

    if args.dry_run:
        for case in cases:
            print(f"{case['id']}  §{case['section']} p{case['page']} #{case['problem']}")
            print(f"    问：{query_for(case)}")
            print(f"    期望：{case['expected']}")
        print(f"\n共 {len(cases)} 条，KB={kb}，未实际提问。")
        return 0

    results = []
    passed = 0
    for idx, case in enumerate(cases, 1):
        print(f"[{idx}/{len(cases)}] {case['id']} §{case['section']} p{case['page']} …", flush=True)
        result = run_case(
            case,
            kb=kb,
            language=args.language,
            timeout=args.timeout,
            page_offset=page_offset,
            retries=args.retries,
        )
        results.append(result)
        passed += 1 if result["passed"] else 0
        flag = "PASS" if result["passed"] else "FAIL"
        print(
            f"    {flag} keywords={result['keyword_hit'][:2]} "
            f"page={result['page_ok']} {result['elapsed_s']}s",
            flush=True,
        )

    total = len(results)
    if not args.keep_sessions:
        removed = 0
        for result in results:
            sid = result.get("session_id")
            if not sid:
                continue
            try:
                proc = subprocess.run(
                    [str(PYTHON), "-m", "deeptutor", "session", "delete", sid],
                    cwd=str(HOME),
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=120,
                    env=dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1"),
                )
                removed += 1 if proc.returncode == 0 else 0
            except subprocess.TimeoutExpired:
                pass
        print(f"已把 {removed}/{total} 个验收会话移到回收站（--keep-sessions 可保留）")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    report_path = Path(args.report) if args.report else HOME / "backups" / f"acceptance-{stamp}.md"
    report_path.parent.mkdir(parents=True, exist_ok=True)

    lines = [
        f"# P0-4 验收报告 {stamp}",
        "",
        f"- 教材：{data['textbook']['title']}（{data['textbook']['author']}），KB=`{kb}`",
        f"- 结果：**{passed}/{total} 通过**",
        "",
        "| 题号 | 节 | 印刷页 | 题 | 关键词 | 页码 | 耗时 | 结论 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in results:
        lines.append(
            f"| {r['id']} | §{r['section']} | {r['page']} | #{r['problem']} | "
            f"{'✓' if r['keyword_ok'] else '✗'} | "
            f"{'—' if r['page_ok'] is None else ('✓' if r['page_ok'] else '✗')} | "
            f"{r['elapsed_s']}s | {'PASS' if r['passed'] else 'FAIL'} |"
        )
    lines.append("")
    for r in results:
        lines += [f"## {r['id']} §{r['section']} p{r['page']} #{r['problem']}", ""]
        if r["stderr"]:
            lines += ["```", r["stderr"], "```", ""]
        lines += ["**答案**", "", r["answer"] or "（空）", ""]
    report_path.write_text("\n".join(lines), encoding="utf-8")

    json_path = report_path.with_suffix(".json")
    json_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\n{passed}/{total} 通过；报告：{report_path}")
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
