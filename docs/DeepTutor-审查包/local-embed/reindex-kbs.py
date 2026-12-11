"""Re-index every DeepTutor knowledge base after an embedding model switch.

Changing the active embedding model changes the index signature (dimension,
binding, model), so existing knowledge bases answer with stale/mismatched
vectors until they are rebuilt. This script logs in, lists the KBs, and asks the
backend to rebuild each one, then waits for completion.

Failure policy (deliberate):
* a KB listing that is not HTTP 200 is a failure, not an empty list;
* a re-index that never reaches a terminal state within ``--timeout`` is a
  failure — ``--timeout 0`` therefore always fails, which makes the flag usable
  as a "just fire the request" mode in tests without pretending it succeeded;
* explicit ``error``/``failed`` state and a KB whose final embedding signature
  differs from the requested one are both failures.

Exit code is 0 only when every selected KB ended ``ready`` with the expected
embedding signature.

Usage
-----
    python reindex-kbs.py --password '<admin password>' [--base http://127.0.0.1:8001]
                          [--only KB_NAME] [--timeout 3600]
                          [--expect-model qwen3-embedding-0.6b] [--expect-dim 1024]
"""

from __future__ import annotations

import argparse
import http.cookiejar
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

TERMINAL_OK = ("ready",)
TERMINAL_BAD = ("error", "failed", "cancelled")


def _fetch(opener, base: str, method: str, path: str, payload=None, timeout: float = 120):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        base + path,
        data=data,
        method=method,
        headers={"Content-Type": "application/json"} if data else {},
    )
    try:
        with opener.open(req, timeout=timeout) as resp:
            body = resp.read().decode()
            return resp.status, (json.loads(body) if body else {})
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode(errors="replace")[:300] if exc.fp else ""
        return exc.code, {"detail": raw}


def _kb_names(listing) -> list[str]:
    if isinstance(listing, dict):
        listing = listing.get("knowledge_bases") or listing.get("items") or []
    return [
        str(kb.get("name") or kb.get("id"))
        for kb in listing or []
        if isinstance(kb, dict) and (kb.get("name") or kb.get("id"))
    ]


def _signature(info: dict) -> tuple[str | None, int | None]:
    model = info.get("embedding_model") or (info.get("embedding") or {}).get("model")
    dim = info.get("embedding_dim") or (info.get("embedding") or {}).get("dim")
    try:
        dim = int(dim) if dim not in (None, "") else None
    except (TypeError, ValueError):
        dim = None
    return (str(model) if model else None, dim)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://127.0.0.1:8001")
    parser.add_argument("--username", default="gaoyiyang797@gmail.com")
    parser.add_argument("--password", required=True)
    parser.add_argument("--only", default=None)
    parser.add_argument("--timeout", type=int, default=3600)
    parser.add_argument("--poll", type=float, default=10.0)
    parser.add_argument("--expect-model", default=None)
    parser.add_argument("--expect-dim", type=int, default=None)
    parser.add_argument(
        "--embedding-selection",
        default=None,
        help='Force a switch, e.g. {"profile_id": "...", "model_id": "..."} '
             "(old KBs pin their original embedding model and otherwise skip reindex).",
    )
    args = parser.parse_args(argv)

    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

    status, body = _fetch(opener, args.base, "POST", "/api/auth/login",
                          {"username": args.username, "password": args.password})
    if status != 200:
        print("login failed:", status, body)
        return 1
    print("logged in as", body.get("username"))

    status, listing = _fetch(opener, args.base, "GET", "/api/knowledge-bases")
    if status != 200:
        print(f"listing failed: HTTP {status} {str(listing)[:200]}")
        return 1
    kbs = _kb_names(listing)
    if args.only:
        kbs = [k for k in kbs if k == args.only]
    print("knowledge bases:", kbs)
    if not kbs:
        print("nothing to re-index")
        return 2

    failures: list[str] = []
    for name in kbs:
        quoted = urllib.parse.quote(name, safe="")
        if args.embedding_selection:
            boundary = "----deeptutor-reindex"
            payload = (
                f"--{boundary}\r\n"
                'Content-Disposition: form-data; name="embedding_model"\r\n\r\n'
                f"{args.embedding_selection}\r\n"
                f"--{boundary}--\r\n"
            ).encode()
            req = urllib.request.Request(
                args.base + f"/api/knowledge-bases/{quoted}/reindex",
                data=payload,
                method="POST",
                headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            )
            try:
                with opener.open(req, timeout=120) as resp:
                    status, answer = resp.status, json.loads(resp.read() or b"{}")
            except urllib.error.HTTPError as exc:
                status = exc.code
                answer = {"detail": exc.read().decode(errors="replace")[:300] if exc.fp else ""}
        else:
            status, answer = _fetch(opener, args.base, "POST", f"/api/knowledge-bases/{quoted}/reindex")

        print(f"[{name}] reindex -> {status} {str(answer)[:160]}")
        if status not in (200, 201, 202):
            failures.append(f"{name}: reindex request HTTP {status}")
            continue

        started = time.time()
        state = "unknown"
        info: dict = {}
        while True:
            if time.time() - started >= max(args.timeout, 0):
                break
            time.sleep(max(min(args.poll, 1.0), 0.0))
            _, info = _fetch(opener, args.base, "GET", f"/api/knowledge-bases/{quoted}")
            state = str(info.get("status") or info.get("state") or "")
            chunks = info.get("chunk_count") or info.get("chunks") or info.get("node_count")
            print(f"  [{name}] {state} chunks={chunks} elapsed={int(time.time() - started)}s")
            if state in TERMINAL_OK or state in TERMINAL_BAD:
                break

        if state in TERMINAL_BAD:
            failures.append(f"{name}: terminal state {state!r}")
            continue
        if state not in TERMINAL_OK:
            failures.append(
                f"{name}: not ready after {args.timeout}s (last state {state or 'unknown'!r})"
            )
            continue

        model, dim = _signature(info)
        if args.expect_model and model != args.expect_model:
            failures.append(f"{name}: embedding model {model!r} != expected {args.expect_model!r}")
        if args.expect_dim and dim != args.expect_dim:
            failures.append(f"{name}: embedding dim {dim!r} != expected {args.expect_dim}")
        if model or dim:
            print(f"[{name}] signature model={model} dim={dim}")

    print("done, failures:", len(failures))
    for line in failures:
        print("  -", line)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
