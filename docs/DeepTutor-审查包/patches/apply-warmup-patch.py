"""Install the startup warm-up + splash page.

Why
---
The API process boots in ~3.6 s because it never imports torch / llama_index.
The first knowledge-base query then pays ~20 s all at once (llama_index 4.2 s
+ torch 3.9 s + sentence_transformers 9.9 s + CrossEncoder 2.4 s), which is
what makes the window look frozen right after launch.

This patch installs ``deeptutor/api/warmup.py`` (source of truth:
``patches/warmup_module.py``):

  * a daemon thread that imports the pipeline, loads the configured reranker and
    runs one throw-away search against the default local knowledge base;
  * ``GET /api/warmup`` - public readiness probe (state + frontend reachability);
  * ``GET /starting``   - splash page with a progress bar that redirects to
    ``http://<host>:3782/chat`` once everything is warm.

Set ``DEEPTUTOR_WARMUP=0`` to disable the warm-up (the splash then redirects
immediately).

Usage::

    python patches/apply-warmup-patch.py            # apply
    python patches/apply-warmup-patch.py --check    # read-only probe
    python patches/apply-warmup-patch.py --revert   # remove
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

PATCH_ID = "warmup"
MODULE_FILE = Path(__file__).with_name("warmup_module.py")
TARGET_REL = Path("deeptutor/api/warmup.py")
MAIN_REL = Path("deeptutor/api/main.py")

INCLUDE_ANCHOR = 'app.include_router(account_page_router, tags=["account"])'
INCLUDE_BLOCK = INCLUDE_ANCHOR + """
from deeptutor.api.warmup import router as warmup_router  # noqa: E402
app.include_router(warmup_router, tags=["warmup"])"""

# Started from the lifespan *after* the server is ready: kicking the imports off
# earlier competes with uvicorn's own start-up and delays the first response
# (measured 39 s -> 62 s), which is worse than showing the splash a bit longer.
START_ANCHOR = "    app.state.ready = True" + chr(10)
START_BLOCK = START_ANCHOR + """    try:  # warm the retrieval stack while the rest of startup runs
        from deeptutor.api.warmup import start_background

        start_background()
    except Exception:
        logger.exception("Failed to start warm-up")
"""


def _home_root() -> Path:
    override = os.environ.get("DEEPTUTOR_HOME")
    return Path(override).resolve() if override else Path(__file__).resolve().parent.parent


def _site() -> Path:
    return _home_root() / ".venv" / "Lib" / "site-packages"


def target() -> Path:
    return _site() / TARGET_REL


def main_py() -> Path:
    return _site() / MAIN_REL


def backup(path: Path, suffix: str) -> Path:
    dest = path.with_name(path.name + ".orig-" + suffix)
    if not dest.exists():
        dest.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    return dest


def applied() -> bool:
    if not target().exists():
        return False
    main = main_py()
    if not main.exists():
        return False
    text = main.read_text(encoding="utf-8")
    return INCLUDE_BLOCK in text and START_BLOCK in text


def apply() -> int:
    site = _site()
    if not site.exists():
        print("error: " + str(site) + " not found (is DEEPTUTOR_HOME set?)")
        return 2
    if not MODULE_FILE.exists():
        print("error: missing module source: " + str(MODULE_FILE))
        return 2
    main = main_py()
    text = main.read_text(encoding="utf-8")
    if applied():
        print("warm-up patch: already applied")
        return 0

    backup(main, PATCH_ID)
    if INCLUDE_BLOCK not in text:
        if INCLUDE_ANCHOR not in text:
            print("error: anchor not found: include_router(account_page_router)")
            return 2
        text = text.replace(INCLUDE_ANCHOR, INCLUDE_BLOCK, 1)
    if START_BLOCK not in text:
        if START_ANCHOR not in text:
            print("error: anchor not found: app.state.ready = True")
            return 2
        text = text.replace(START_ANCHOR, START_BLOCK, 1)
    main.write_text(text, encoding="utf-8")

    target().parent.mkdir(parents=True, exist_ok=True)
    target().write_text(MODULE_FILE.read_text(encoding="utf-8"), encoding="utf-8")
    print("warm-up patch: applied (warmup.py written, main.py hooked)")
    return 0


def revert() -> int:
    removed = False
    if target().exists():
        target().unlink()
        removed = True
    main = main_py()
    if main.exists():
        text = main.read_text(encoding="utf-8")
        original = text
        text = text.replace(INCLUDE_BLOCK, INCLUDE_ANCHOR, 1)
        text = text.replace(START_BLOCK, START_ANCHOR, 1)
        if text != original:
            main.write_text(text, encoding="utf-8")
            removed = True
    print("warm-up patch: reverted" if removed else "warm-up patch: nothing to revert")
    return 0


def check() -> int:
    if applied():
        print("warm-up patch: applied")
        return 0
    if not _site().exists():
        print("warm-up patch: not applied (no site-packages at " + str(_site()) + ")")
        return 1
    print("warm-up patch: not applied")
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Install the warm-up + splash page patch")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--check", action="store_true", help="report status without writing")
    group.add_argument("--revert", action="store_true", help="remove the patch")
    args = parser.parse_args(argv)
    if args.check:
        return check()
    if args.revert:
        return revert()
    return apply()


if __name__ == "__main__":
    raise SystemExit(main())
