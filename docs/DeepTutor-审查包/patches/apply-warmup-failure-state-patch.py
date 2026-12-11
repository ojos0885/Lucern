"""Stop the warm-up from reporting "ready" when nothing could be warmed.

Symptom
-------
`LOCAL_API=http://127.0.0.1:8123` (the local embedding/rerank service) is down.
The splash page still walks the progress bar to 100 %, says "就绪，正在打开界面…",
and enters the app.  The first question then dies inside retrieval with

    Connection refused ... http://127.0.0.1:8123/v1/embeddings

Root cause
----------
`_warm()` treats a failing knowledge base as a per-KB nuisance:

    except Exception as exc:      # one bad KB must not abort the rest
        logger.warning(...)
        continue

and then unconditionally falls through to

    _update(status="ready", stage="就绪", progress=100)

So "every index failed" and "one unimportant index failed" produce the same
state: ready.  Nothing above the loop ever sees the exception, and the splash
page — which only distinguishes error/skipped/ready — has no reason to stop.

Fix
---
1. Collect per-KB failures in `failures` and expose them in the snapshot.
2. If there were candidates but *none* warmed, report `status="error"` with the
   aggregated reason (kb: exception) instead of `ready`.
3. The `/starting` page no longer auto-enters the app on error: it stops, keeps
   the reason on screen, and offers 「重试预热」 / 「仍要进入」.

Patch hygiene
-------------
* ``--check`` is strictly read-only.
* ``--revert`` applies the inverse edit instead of restoring a ``.orig`` file.
* Original newline style is preserved on write.

Usage
-----
    python apply-warmup-failure-state-patch.py [--home PATH] [--check] [--revert]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

MARKER = "DEEPTUTOR_PATCH: warmup_failure_state"

TARGET_REL = "deeptutor/api/warmup.py"

# ---------------------------------------------------------------- state fields
ORIGINAL_STATE = '''    "warmed": [],
    "error": "",
}
'''

PATCHED_STATE = '''    "warmed": [],
    # DEEPTUTOR_PATCH: warmup_failure_state
    # Per-KB failures, so the splash page can explain *why* it is not ready.
    "failures": [],
    "error": "",
}
'''

# ------------------------------------------------------------- snapshot copy
ORIGINAL_GET_STATE = '''        snapshot["warmed"] = list(_STATE.get("warmed") or [])
'''

PATCHED_GET_STATE = '''        snapshot["warmed"] = list(_STATE.get("warmed") or [])
        snapshot["failures"] = list(_STATE.get("failures") or [])  # DEEPTUTOR_PATCH: warmup_failure_state
'''

# ------------------------------------------------------------ failure bucket
ORIGINAL_WARMED = '''    warmed: list[dict[str, Any]] = []
    stages: list[dict[str, Any]] = []
'''

PATCHED_WARMED = '''    warmed: list[dict[str, Any]] = []
    # DEEPTUTOR_PATCH: warmup_failure_state
    failures: list[dict[str, Any]] = []
    stages: list[dict[str, Any]] = []
'''

# ----------------------------------------------------------- per-KB handler
ORIGINAL_KB_EXCEPT = '''            search_started = time.perf_counter()
            try:
                asyncio.run(service.search("预热", kb_name))
            except Exception as exc:  # one bad KB must not abort the rest
                logger.warning("warm-up: %s failed (%s)", kb_name, exc)
                continue
'''

PATCHED_KB_EXCEPT = '''            search_started = time.perf_counter()
            result = None
            try:
                result = asyncio.run(service.search("预热", kb_name))
            except Exception as exc:  # one bad KB must not abort the rest
                logger.warning("warm-up: %s failed (%s)", kb_name, exc)
                # DEEPTUTOR_PATCH: warmup_failure_state
                failures.append({"kb": kb_name, "error": f"{type(exc).__name__}: {exc}"})
                _update(failures=list(failures))
                continue
            # A degraded search does not raise: it answers with an error_type and
            # empty content (e.g. embedding_binding_unavailable when the local
            # embedding service is down).  Treat that as a failure too.
            problem = search_problem(result)
            if problem:
                logger.warning("warm-up: %s degraded (%s)", kb_name, problem)
                failures.append({"kb": kb_name, "error": problem})
                _update(failures=list(failures))
                continue
'''

# ------------------------------------------------------------------- helper
ORIGINAL_HELPER = '''MAX_KBS = max(1, int(os.environ.get("DEEPTUTOR_WARMUP_KBS", "2")))
'''

PATCHED_HELPER = '''MAX_KBS = max(1, int(os.environ.get("DEEPTUTOR_WARMUP_KBS", "2")))


# DEEPTUTOR_PATCH: warmup_failure_state
def search_problem(result: Any) -> str:
    """Explain why a warm-up search came back degraded ("" when it looks fine).

    ``RAGService.search`` never raises for stack problems: with the local
    embedding service down it returns ``{"answer": "The bound embedding model
    configuration changed...", "content": "", "error_type":
    "embedding_binding_unavailable"}``.  Only checking exceptions is what made
    warm-up report 就绪 and then fail on the user's first question.
    """
    if not isinstance(result, dict):
        return "检索返回了无法识别的结果"
    kind = str(result.get("error_type") or "").strip()
    if kind:
        detail = str(result.get("answer") or "").strip()[:160]
        return f"{kind}: {detail}" if detail else kind
    content = result.get("content")
    if isinstance(content, str) and not content.strip():
        return "检索结果为空"
    return ""
'''

ORIGINAL_READY = '''        total = time.perf_counter() - started
        _update(
            status="ready",
'''

PATCHED_READY = '''        # DEEPTUTOR_PATCH: warmup_failure_state
        # Nothing warmed at all: that is a broken stack, not "ready".  Reporting
        # ready here is what sent users into an app whose first query dies.
        if targets and not warmed:
            reason = "; ".join(
                f"{item.get('kb')}: {item.get('error')}" for item in failures
            ) or "没有可用的检索结果"
            logger.error("warm-up failed for every candidate: %s", reason)
            _update(
                status="error",
                stage="检索预热失败",
                error=f"{len(targets)} 个知识库都没能预热：{reason}",
                failures=list(failures),
                finished_at=time.time(),
                seconds=round(time.perf_counter() - started, 2),
                progress=100,
            )
            return

        total = time.perf_counter() - started
        _update(
            status="ready",
            failures=list(failures),
'''

# ------------------------------------------------------------- splash script
ORIGINAL_ERROR_BRANCH = '''    if ((st === 'skipped' || st === 'error') && s.frontend_ready) {{
      done = true;
      location.replace(target);
      return;
    }}
    if (st === 'error') hintEl.textContent = '预热失败，正在进入（首次查询可能较慢）';
'''

PATCHED_ERROR_BRANCH = '''    if (st === 'skipped' && s.frontend_ready) {{
      done = true;
      location.replace(target);
      return;
    }}
    // DEEPTUTOR_PATCH: warmup_failure_state
    // A failed warm-up is a dead retrieval stack: stop here, say why, and make
    // entering the app an explicit choice instead of an automatic one.
    if (st === 'error') {{
      done = true;
      fillEl.style.width = '100%';
      fillEl.style.background = '#e5484d';
      stageEl.textContent = '预热失败：' + (s.stage || '检索服务不可用');
      hintEl.textContent = s.error || '检索服务没有就绪；现在进入的话第一次提问会直接报错。';
      hintEl.style.color = '#f0a4a6';
      const box = document.createElement('div');
      box.style.cssText = 'margin-top:18px;display:flex;gap:10px;justify-content:center';
      const retry = document.createElement('button');
      retry.textContent = '重试预热';
      retry.style.cssText = 'padding:8px 18px;border-radius:8px;border:0;' +
        'background:#406EEB;color:#fff;font-size:13px;cursor:pointer';
      retry.onclick = async () => {{
        retry.disabled = true;
        retry.textContent = '正在重试…';
        try {{ await fetch('/api/warmup', {{method: 'POST'}}); }} catch (e) {{}}
        done = false;
        progress = 6;
        hintEl.style.color = '';
        document.querySelectorAll('.card .actions').forEach(el => el.remove());
        setTimeout(poll, 600);
      }};
      box.className = 'actions';
      const enter = document.createElement('a');
      enter.textContent = '仍要进入';
      enter.href = target;
      enter.style.cssText = 'padding:8px 14px;border-radius:8px;border:1px solid #3a4250;' +
        'color:#c8cdd8;font-size:13px;text-decoration:none';
      box.append(retry, enter);
      document.querySelector('.card').appendChild(box);
      return;
    }}
'''

EDITS = (
    (ORIGINAL_HELPER, PATCHED_HELPER),
    (ORIGINAL_STATE, PATCHED_STATE),
    (ORIGINAL_GET_STATE, PATCHED_GET_STATE),
    (ORIGINAL_WARMED, PATCHED_WARMED),
    (ORIGINAL_KB_EXCEPT, PATCHED_KB_EXCEPT),
    (ORIGINAL_READY, PATCHED_READY),
    (ORIGINAL_ERROR_BRANCH, PATCHED_ERROR_BRANCH),
)


def find(home: Path, rel: str) -> Path:
    for pattern in (f".venv/Lib/site-packages/{rel}", f".venv/lib/*/site-packages/{rel}"):
        hits = sorted(home.glob(pattern))
        if hits:
            return hits[0]
    raise SystemExit(f"{rel} not found under {home}")


def read_source(path: Path) -> tuple[str, str]:
    """Return (text normalised to LF, newline style to restore on write)."""
    with path.open(encoding="utf-8", newline="") as handle:
        raw = handle.read()
    crlf = chr(13) + chr(10)
    style = crlf if crlf in raw else chr(10)
    return raw.replace(crlf, chr(10)), style


def write_source(path: Path, text: str, style: str) -> None:
    # newline="" keeps the byte layout stable: LF never becomes CRLF on Windows.
    payload = text.replace(chr(10), style)
    with path.open("w", encoding="utf-8", newline="") as handle:
        handle.write(payload)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--check", action="store_true", help="report status only (read-only)")
    parser.add_argument("--revert", action="store_true", help="undo only this patch's edits")
    args = parser.parse_args(argv)

    path = find(args.home, TARGET_REL)
    text, style = read_source(path)
    applied = MARKER in text

    if args.check:
        print(f"apply-warmup-failure-state: {'applied' if applied else 'not applied'}")
        return 0 if applied else 1

    if args.revert:
        if not applied:
            print("not applied — nothing to revert")
            return 0
        for original, patched in reversed(EDITS):
            if patched not in text:
                print(f"warning: fragment not found while reverting in {path}")
                continue
            text = text.replace(patched, original, 1)
        write_source(path, text, style)
        print(f"reverted {path}")
        return 0

    if applied:
        print("already patched — nothing to do")
        return 0

    for original, _patched in EDITS:
        if original not in text:
            print(f"unexpected layout in {path} (upstream changed); aborting")
            return 1

    for original, patched in EDITS:
        text = text.replace(original, patched, 1)
    write_source(path, text, style)
    print(f"patched -> {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
