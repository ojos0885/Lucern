#!/usr/bin/env python3
"""P0-4 固定验收：按 dt-accept-cases.json 逐条提问，比对答案要点与教材页码。

用法：
    python tools/dt-accept.py                 # 跑全部 20 条
    python tools/dt-accept.py --only A01,A05  # 只跑指定题
    python tools/dt-accept.py --dry-run       # 只打印将要问的问题
    python tools/dt-accept.py --report out.md # 报告路径（默认 backups/acceptance-<ts>.md）

判分范围：最终答复末尾的JSON答案、明确基准的整数页号及全部命名结果。
工具文本不参与判分；空答复和执行错误记 ERROR，未配置断言记 SKIP。
PASS仅表示固定自动断言通过，推导与额外教学解释仍需要人工复核。
每次尝试单独保留，重试不会覆盖首次结果；退出码仅在所有选中题PASS时为0。
"""

from __future__ import annotations

import argparse
import hashlib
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
EVALUATOR_VERSION = "3.0"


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


def final_answer(text: str) -> str:
    """Only the explicit final-answer section, never restated problem data."""
    markers = list(re.finditer(r"(?:最终答案|Final\s+answer)\s*(?:\*\*)?\s*[:：]\s*(?:\*\*)?", text, re.I))
    return text[markers[-1].end():].strip() if markers else ""


def normalize_value(value: str) -> str:
    """Formatting only; preserve all mathematical operators and grouping.

    This deliberately isn't symbolic algebra. Unlisted equivalent forms fail
    the fixed check and can be reviewed, rather than passing on a substring.
    """
    if re.search(r"\d\s+\d", value):
        return value  # Do not join separate numbers into an accepted value.
    for old, new in {"−": "-", "²": "^2", "³": "^3", "π": "pi"}.items():
        value = value.replace(old, new)
    return re.sub(r"\s+", "", value)


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate answer field: {key}")
        result[key] = value
    return result


def _invalid_constant(value: str):
    raise ValueError(f"Invalid JSON constant: {value}")


def answer_payload(section: str) -> dict:
    if section.startswith("```"):
        fenced = re.fullmatch(r"```(?:json)?\s*\n(.*?)\n```", section, re.S | re.I)
        if not fenced:
            raise ValueError("Final answer must contain one complete JSON object")
        section = fenced[1]
    payload = json.loads(section, object_pairs_hook=_unique_object,
                         parse_constant=_invalid_constant)
    if not isinstance(payload, dict) or set(payload) != {"page", "answers"}:
        raise ValueError("Final answer requires exactly page and answers")
    return payload


def evaluate_answer(case: dict, answer: str, *, page_offset: int | None = None) -> dict:
    section = final_answer(answer)
    spec = case.get("answer_spec")
    matched, missing, unexpected = [], [], []
    format_error = ""
    page_ok = False if case.get("page_must_hit", True) else None
    try:
        payload = answer_payload(section)
        page = payload["page"]
        if isinstance(page, dict) and set(page) == {"basis", "number"} and type(page["number"]) is int:
            if page_ok is not None:
                page_ok = (page["basis"] == "printed" and page["number"] == case["page"]) or (
                    page["basis"] == "pdf" and page_offset is not None and page["number"] == case["page"] + page_offset)
        values = payload["answers"]
        if not isinstance(values, dict):
            raise ValueError("answers must be an object of named result strings")
        if spec:
            unexpected = sorted(set(values) - set(spec))
            for name, rule in spec.items():
                value = values.get(name)
                if isinstance(value, str) and normalize_value(value) in {normalize_value(s) for s in rule["accepted"]}:
                    matched.append(name)
                else:
                    missing.append(name)
    except (ValueError, TypeError) as exc:
        format_error = str(exc)
        missing = list(spec or {})
    forbidden = [p for p in case.get("forbidden_patterns", []) if re.search(p, normalize(answer), re.I)]
    keyword_ok = bool(spec and not missing and not unexpected and not format_error and not forbidden)
    status = "PASS" if keyword_ok and page_ok is not False else "FAIL"
    if not answer.strip():
        status = "ERROR"
    elif not spec:
        status = "SKIP"
    return {"status": status, "passed": status == "PASS", "keyword_ok": keyword_ok,
            "keyword_hit": matched, "page_ok": page_ok,
            "missing_fields": missing, "unexpected_fields": unexpected, "format_error": format_error,
            "final_answer_present": bool(section), "forbidden_hits": forbidden,
            "semantic_review_required": True}


def query_for(case: dict) -> str:
    """Ask the way a student looks a problem up: number first, then solve.

    Naming the section and problem number lets the llamaindex pipeline take its
    structural `exercise_lookup` path instead of plain top-k retrieval; that
    path is what knows the exercise sits on printed page 92 of this book.
    """
    return (
        f"Strang《Calculus》Third Edition 的 §{case['section']} 习题第 {case['problem']} 题"
        f"在教材第几页？请先给出它所在的印刷页码并复述原题，再完整解答。\n\n"
        f"题目条件：{case['condition']}\n\n"
        "完成推导后，最后单独写‘最终答案：’，其后只写一个合法JSON对象，不追加文字。"
        '格式为 {"page":{"basis":"printed","number":整数},"answers":{字段名:"完整结果字符串"}}。'
        "page.basis若使用PDF物理页号则为pdf；number必须是准确的整数页号。"
        "answers必须包含下列全部字段，每个值只填完整结果，不填解释、单位或等号左侧。"
        "公式用普通ASCII，如x^2、sqrt(x)、sin(x)、pi，乘号用*，分数/指数分组用括号；"
        "小数/分数也写为JSON字符串。不要增加字段。字段定义：\n"
        + "\n".join(f"- {name}: {rule['description']}" for name, rule in case.get("answer_spec", {}).items())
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
    except OSError as exc:
        return "", f"process launch failed: {type(exc).__name__}: {exc}", -2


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
        if not isinstance(event, dict):
            continue
        etype = event.get("type")
        if etype == "session" and not session_id:
            session_id = event.get("session_id") or ""
        if etype == "result":
            meta = event.get("metadata") or {}
            if isinstance(meta, dict):
                value = meta.get("response") or meta.get("content")
                if isinstance(value, str):
                    answer = value
        elif etype in {"tool_call", "tool_result", "tool"}:
            tools.append(json.dumps(event.get("metadata") or {}, ensure_ascii=False))
    return answer, tools, session_id


def error_events(stdout: str) -> list[str]:
    errors = []
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except (ValueError, TypeError):
            continue
        if isinstance(event, dict) and event.get("type") in {"error", "failed", "failure"}:
            errors.append(json.dumps(event, ensure_ascii=False)[:800])
    return errors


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
    history = []
    if case.get("skip"):
        return {"id": case["id"], "section": case["section"], "page": case["page"],
                "problem": case["problem"], "status": "SKIP", "passed": False,
                "keyword_ok": False, "keyword_hit": [], "page_ok": None,
                "answer": "", "stderr": str(case["skip"]), "elapsed_s": 0,
                "attempts": 0, "attempt_history": [], "session_id": "", "exit_code": None}
    while True:
        attempts += 1
        stdout, stderr, code = _attempt(case, kb=kb, language=language, timeout=timeout)
        answer, tools, session_id = _parse(stdout)
        errors = error_events(stdout)
        evaluation = evaluate_answer(case, answer, page_offset=page_offset)
        if code != 0 or errors:
            evaluation.update(status="ERROR", passed=False)
        history.append({"attempt": attempts, "exit_code": code, "status": evaluation["status"],
                        "session_id": session_id, "answer": answer, "stderr": stderr,
                        "errors": errors, "checks": evaluation.copy()})
        limited = any(hint.lower() in (stderr + "\n" + "\n".join(errors)).lower() for hint in RATE_LIMIT_HINTS)
        if limited and attempts <= retries:
            print(f"    rate limited (attempt {attempts}); waiting {retry_wait}s", flush=True)
            time.sleep(retry_wait)
            continue
        break

    return {
        **evaluation,
        "id": case["id"],
        "section": case["section"],
        "page": case["page"],
        "problem": case["problem"],
        "session_id": session_id,
        "elapsed_s": round(time.time() - started, 1),
        "attempts": attempts,
        "attempt_history": history,
        "first_attempt_status": history[0]["status"],
        "exit_code": code,
        "answer": answer.strip(),
        "stderr": (stderr or "").strip(),
    }


def main() -> int:
    # Explicit opt-in keeps historical 20-case protocols reproducible.
    if any(arg == '--registry' or arg.startswith('--registry=') for arg in sys.argv[1:]):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from dt_accept_v4 import main as registry_main
        return registry_main(sys.argv[1:])
    parser = argparse.ArgumentParser(description="DeepTutor P0-4 acceptance runner")
    parser.add_argument("--cases", default=str(CASES_PATH))
    parser.add_argument("--only", default="", help="逗号分隔的 case id，如 A01,A05")
    parser.add_argument("--kb", default="", help="覆盖教材知识库名")
    parser.add_argument("--language", default="zh")
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--retries", type=int, default=2, help="遇到 429 时的重试次数")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--report", default="")
    parser.add_argument("--model-tag", default="unspecified", help="用于复现实验的模型/配置版本标签")
    parser.add_argument("--corpus-tag", default="unspecified", help="教材解析与索引版本标签")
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
        unknown = wanted - {case["id"] for case in cases}
        if unknown:
            parser.error("Unknown case IDs: " + ", ".join(sorted(unknown)))
        cases = [case for case in cases if case["id"] in wanted]
    if not cases:
        parser.error("No acceptance cases selected")
    if args.timeout <= 0 or args.retries < 0:
        parser.error("timeout must be positive and retries nonnegative")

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
        flag = result["status"]
        print(
            f"    {flag} keywords={result['keyword_hit'][:2]} "
            f"page={result['page_ok']} {result['elapsed_s']}s",
            flush=True,
        )

    total = len(results)
    if not args.keep_sessions:
        removed = 0
        session_ids = {attempt["session_id"] for r in results for attempt in r["attempt_history"] if attempt.get("session_id")}
        for sid in session_ids:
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
            except (subprocess.TimeoutExpired, OSError):
                pass
        print(f"已把 {removed}/{len(session_ids)} 个验收会话移到回收站（--keep-sessions 可保留）")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    report_path = Path(args.report) if args.report else HOME / "backups" / f"acceptance-{stamp}.md"
    report_path.parent.mkdir(parents=True, exist_ok=True)

    lines = [
        f"# P0-4 验收报告 {stamp}",
        "",
        f"- 教材：{data['textbook']['title']}（{data['textbook']['author']}），KB=`{kb}`",
        f"- 自动断言：**{passed}/{total} 通过**，不代表推导与教学解释已人工验收。",
        f"- 首次通过：{sum(r.get('first_attempt_status') == 'PASS' for r in results)}/{total}；各次重试详见JSON。",
        "- 状态：" + ", ".join(f"{s}={sum(r['status'] == s for r in results)}" for s in ("PASS", "FAIL", "ERROR", "SKIP")),
        f"- 评估器：{EVALUATOR_VERSION}；模型标签：{args.model_tag}；解析/索引标签：{args.corpus_tag}",
        "",
        "| 题号 | 节 | 印刷页 | 题 | 完整字段 | 页码 | 耗时 | 结论 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in results:
        lines.append(
            f"| {r['id']} | §{r['section']} | {r['page']} | #{r['problem']} | "
            f"{'✓' if r['keyword_ok'] else '✗'} | "
            f"{'—' if r['page_ok'] is None else ('✓' if r['page_ok'] else '✗')} | "
            f"{r['elapsed_s']}s | {r['status']} |"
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
    metadata = {"evaluator_version": EVALUATOR_VERSION,
                "evaluator_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                "cases_sha256": hashlib.sha256(Path(args.cases).read_bytes()).hexdigest(),
                "model_tag": args.model_tag, "corpus_tag": args.corpus_tag,
                "kb": kb, "python": sys.version, "selected_ids": [c["id"] for c in cases],
                "evaluation_scope": "fixed final-answer/page assertions; explanations need semantic review"}
    report_path.with_suffix(".meta.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\n{passed}/{total} 通过；报告：{report_path}")
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
