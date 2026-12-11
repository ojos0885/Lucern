#!/usr/bin/env python
"""Inject the warm-up badge into every DeepTutor page (checklist item A12).

Problem: warm-up only shows progress on the splash page. If the user lands on the
app directly (bookmark, reload, or the window restored after a reboot) there is
no visible sign that retrieval is still warming up — the first question just
feels slow.  The badge fixes that: a small corner pill says
"正在预热检索 · 45%" and disappears once warm-up is ready.

Implementation notes
--------------------
* The badge script is written to the front-end `public/` directory and included
  as `<script src="/badge.js" defer>` — same origin as the app, so it can poll
  the existing Next.js proxy `/api/warmup` (verified working) without CORS.
* Two places need the tag: the root layout chunk (dynamic rendering) and every
  prerendered `*.html` under `.next/server/app` (the pages the user actually
  gets first — they were rendered at build time).
* Both front-end copies are patched: the packaged one and the runtime copy that
  is actually served (the runtime copy is re-created from the packaged one on
  upgrade).

Usage:
    python apply-warmup-badge-patch.py [--home DIR] [--check|--revert]
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

SITE = ".venv/Lib/site-packages"
# Chunk filenames are content-hashed and change on every build (5976.js in the
# pip wheel, 3896.js after a local `npm run build`), so the layout chunk is
# discovered by its content instead of by name.
CHUNK_DIR = ".next/server/chunks"
TAG = '<script src="/badge.js" defer></script>'
LAYOUT_OLD = '(0,d.jsx)("head",{children:(0,d.jsx)(i,{})})'
LAYOUT_NEW = (
    '(0,d.jsx)("head",{children:[(0,d.jsx)(i,{}),'
    '(0,d.jsx)("script",{src:"/badge.js",defer:!0})]})'
)
MARKER = "DEEPTUTOR_PATCH: warmup_badge"
BADGE_SRC = r"""
// DeepTutor warm-up badge (injected by apply-warmup-badge-patch.py).
// Shows a corner pill while retrieval warm-up runs, then removes itself.
(function () {
  var done = false, pill = null, tries = 0;
  function remove() {
    if (pill) { pill.style.opacity = '0'; setTimeout(function () { pill.remove(); }, 400); pill = null; }
    done = true;
  }
  function show(text) {
    if (!pill) {
      pill = document.createElement('div');
      pill.style.cssText =
        'position:fixed;right:14px;bottom:14px;z-index:2147483000;padding:7px 12px;' +
        'border-radius:999px;font:12px/1.4 "Segoe UI",system-ui;color:#dfe4ee;' +
        'background:rgba(24,30,44,.92);border:1px solid #2b3448;' +
        'box-shadow:0 6px 20px rgba(0,0,0,.35);transition:opacity .4s;pointer-events:none';
      document.body.appendChild(pill);
    }
    pill.textContent = text;
  }
  function tick() {
    if (done) return;
    fetch('/api/warmup', { cache: 'no-store' })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (s) {
        if (!s) { if (++tries > 3) remove(); else setTimeout(tick, 1500); return; }
        if (s.status === 'ready' || s.status === 'skipped') { remove(); return; }
        if (s.status === 'running' || s.status === 'idle') {
          var p = typeof s.progress === 'number' ? s.progress : 5;
          show('正在预热检索 · ' + (s.stage ? s.stage + ' ' : '') + p + '%');
        }
        setTimeout(tick, 1200);
      })
      .catch(function () { if (++tries > 3) remove(); else setTimeout(tick, 1500); });
  }
  setTimeout(tick, 900);
})();
"""


def _home_root(arg: str | None) -> Path:
    if arg:
        return Path(arg).resolve()
    override = os.environ.get("DEEPTUTOR_HOME")
    if override:
        return Path(override).resolve()
    return Path(__file__).resolve().parents[1]


def _web_roots(root: Path) -> list[Path]:
    # Staged deploy (see dt-web-deploy.py): patch the staging template only.
    staged = os.environ.get("DEEPTUTOR_WEB_TEMPLATE")
    if staged:
        return [Path(staged)]
    return [
        root / SITE / "deeptutor_web",
        root / "data" / "user" / "runtime" / "web",
    ]


def _html_files(web: Path) -> list[Path]:
    base = web / ".next" / "server" / "app"
    return sorted(base.rglob("*.html")) if base.is_dir() else []


def _layout_chunks(web: Path) -> list[Path]:
    """Chunks that carry the root layout's ``<head>`` JSX.

    Discovered by content: the build hash in the filename is not stable across
    ``npm run build`` runs, so hardcoding ``5976.js`` only worked for the wheel.
    """
    base = web / CHUNK_DIR
    if not base.is_dir():
        return []
    out: list[Path] = []
    for path in sorted(base.glob("*.js")):
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if LAYOUT_OLD in text or "/badge.js" in text:
            out.append(path)
    return out


def apply(root: Path) -> int:
    touched = 0
    for web in _web_roots(root):
        if not web.is_dir():
            print(f"skip (missing): {web}")
            continue

        public = web / "public"
        public.mkdir(parents=True, exist_ok=True)
        badge = public / "badge.js"
        if badge.read_text(encoding="utf-8") != BADGE_SRC if badge.is_file() else True:
            badge.write_text(BADGE_SRC, encoding="utf-8")
            print(f"wrote: {badge}")

        for chunk in _layout_chunks(web):
            text = chunk.read_text(encoding="utf-8")
            if LAYOUT_OLD in text and TAG not in text:
                chunk.with_suffix(chunk.suffix + ".orig-badge").write_text(text, encoding="utf-8")
                chunk.write_text(
                    text.replace(LAYOUT_OLD, LAYOUT_NEW, 1) + f"\n// {MARKER}\n",
                    encoding="utf-8",
                )
                touched += 1
                print(f"patched layout: {chunk.name}")

        for html in _html_files(web):
            text = html.read_text(encoding="utf-8")
            if TAG in text:
                continue
            if "</body>" not in text:
                continue
            html.write_text(text.replace("</body>", TAG + "</body>", 1), encoding="utf-8")
            touched += 1
    print(f"patched {touched} file(s)")
    return 0


def revert(root: Path) -> int:
    restored = 0
    for web in _web_roots(root):
        for chunk in _layout_chunks(web):
            backup = chunk.with_suffix(chunk.suffix + ".orig-badge")
            if backup.is_file():
                chunk.write_text(backup.read_text(encoding="utf-8"), encoding="utf-8")
                backup.unlink()
                restored += 1
                print(f"restored: {chunk.name}")
        for html in _html_files(web):
            text = html.read_text(encoding="utf-8")
            if TAG in text:
                html.write_text(text.replace(TAG, "", 1), encoding="utf-8")
                restored += 1
        badge = web / "public" / "badge.js"
        if badge.is_file():
            badge.unlink()
    print(f"restored {restored} file(s)")
    return 0


def check(root: Path) -> int:
    bad = 0
    for web in _web_roots(root):
        chunks = _layout_chunks(web)
        # The chunk carries the JSX form `src:"/badge.js"`, the html files carry
        # the rendered <script> tag — look for the common substring in both.
        chunk_ok = any("/badge.js" in p.read_text(encoding="utf-8", errors="ignore")
                       for p in chunks)
        files = _html_files(web)
        html_bad = [p for p in files if TAG not in p.read_text(encoding="utf-8")]
        print(
            f"{web}: layout={'applied' if chunk_ok else 'not applied'}"
            f" ({len(chunks)} candidate chunk(s)), "
            f"html={len(files) - len(html_bad)}/{len(files)} tagged"
        )
        if not chunk_ok or html_bad:
            bad += 1
    return 0 if bad == 0 else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", help="DeepTutor install root")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--check", action="store_true")
    group.add_argument("--revert", action="store_true")
    args = parser.parse_args(argv)
    root = _home_root(args.home)
    if args.check:
        return check(root)
    if args.revert:
        return revert(root)
    return apply(root)


if __name__ == "__main__":
    sys.exit(main())
