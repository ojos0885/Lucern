#!/usr/bin/env python
"""Import-quality spot check for one knowledge-base document (task T10).

Runs against the parse cache and the review log directly — no HTTP, no server
restart — so a review can happen in a window where deploy is not allowed. The
UI (``KbQualityReview``) calls the same service module over
``/api/quality-review``; this tool is the headless twin.

Typical session:

    # what does the parse look like at a glance?
    python tools/dt-quality-review.py catalog --kb MIT微积分-Strang --source MIT微积分.pdf

    # pick 5 pages (seeded random + page 23), then look at each one
    python tools/dt-quality-review.py sample --kb MIT微积分-Strang --source MIT微积分.pdf \
        --count 5 --pages 23
    python tools/dt-quality-review.py show --kb MIT微积分-Strang --source MIT微积分.pdf \
        --page 23 --image data/tmp/p23.png

    # record the verdicts, then read the summary
    python tools/dt-quality-review.py record --kb MIT微积分-Strang --source MIT微积分.pdf \
        --page 23 --verdict issue --issue caption_missing:low:三张图都没有图注
    python tools/dt-quality-review.py summary --kb MIT微积分-Strang

The original page image is rendered from the KB's own ``raw/`` copy, so
``--image`` produces the same pixels the reader's compare slider shows.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any


def _bootstrap(src: Path | None, home: Path | None) -> None:
    """Prefer the source checkout so a fix is testable before it is deployed.

    ``DEEPTUTOR_HOME`` must be set *before* ``deeptutor`` is imported: the
    runtime-home resolution is what decides which ``data/`` tree this tool
    reads. Getting it wrong silently reviews an empty library, so the default
    is the install root this script lives in.
    """
    if home is not None:
        os.environ.setdefault("DEEPTUTOR_HOME", str(home))
    if src is None:
        return
    src = src.resolve()
    if (src / "deeptutor").is_dir() and str(src) not in sys.path:
        sys.path.insert(0, str(src))


def _library_root(explicit: str | None) -> Path:
    if explicit:
        return Path(explicit).expanduser().resolve()
    from deeptutor.multi_user.paths import get_admin_path_service

    return get_admin_path_service().get_knowledge_bases_root().resolve()


def _kb_dir(args: argparse.Namespace) -> Path:
    if getattr(args, "kb_dir", ""):
        return Path(args.kb_dir).expanduser().resolve()
    return _library_root(getattr(args, "library_root", None)) / args.kb


def _paths(args: argparse.Namespace):
    from deeptutor.multi_user.paths import get_admin_path_service
    from deeptutor.quality.review import review_root

    service = get_admin_path_service()
    return service.get_parse_cache_root(), review_root(service)


def _print(payload: Any) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def cmd_catalog(args: argparse.Namespace) -> int:
    from deeptutor.quality.review import page_catalog

    parse_cache_root, _ = _paths(args)
    catalog = page_catalog(_kb_dir(args), args.source, parse_cache_root=parse_cache_root)
    if args.json:
        _print(catalog)
        return 0
    flagged = [row for row in catalog["pages"] if row["flags"]]
    print(
        f"{args.kb} / {args.source}: {catalog['page_count']} 页 · "
        f"{catalog['parse_engine'] or '?'} · 文本来源 {catalog['text_source']} · "
        f"印刷页偏移 {catalog['page_offset']:+d}"
    )
    counts: dict[str, int] = {}
    for row in catalog["pages"]:
        for flag in row["flags"]:
            counts[flag] = counts.get(flag, 0) + 1
    print(f"规则提示命中页: {len(flagged)}/{len(catalog['pages'])}  分布: {counts or '{}'}")
    print(f"逐页重解析: {catalog['reparse']['reason']}")
    return 0


def cmd_sample(args: argparse.Namespace) -> int:
    from deeptutor.quality.review import sample_pages

    parse_cache_root, _ = _paths(args)
    pages = [part for part in (args.pages or "").replace("，", ",").split(",") if part.strip()]
    result = sample_pages(
        _kb_dir(args),
        args.source,
        parse_cache_root=parse_cache_root,
        count=args.count,
        pages=pages,
        seed=args.seed or None,
    )
    if args.json:
        _print(result)
        return 0
    print(
        f"抽查 {len(result['pages'])} 页（seed={result['seed']}）："
        f"指定 {result['explicit'] or '无'} · 随机 {result['sampled']}"
    )
    print(f"页数 {result['page_count']} · 全篇印刷页偏移 {result['page_offset']:+d}")
    for page in result["pages"]:
        print(f"  - 第 {page} 页")
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    from deeptutor.quality.review import page_detail

    parse_cache_root, _ = _paths(args)
    detail = page_detail(
        _kb_dir(args), args.source, args.page, parse_cache_root=parse_cache_root
    )
    if args.image:
        from deeptutor.services.rag.source_visuals import page_image

        target = Path(args.image).expanduser()
        target.parent.mkdir(parents=True, exist_ok=True)
        record, pixels = page_image(_kb_dir(args), args.source, args.page)
        target.write_bytes(pixels)
        detail["image"] = {
            "path": str(target),
            "bytes": len(pixels),
            "mime": record.get("mime_type"),
        }
    if args.json:
        _print(detail)
        return 0
    print(
        f"第 {detail['page']}/{detail['page_count']} 页 · {detail['chars']} 字符 · "
        f"印刷页 {detail['printed_page'] or '?'} · 偏移 {detail['page_offset']:+d}"
    )
    if detail["flags"]:
        print("规则提示：")
        for flag in detail["flags"]:
            print(f"  - [{flag['type']}/{flag['severity']}] {flag['detail']}")
    else:
        print("规则提示：无")
    if detail.get("image"):
        print(f"原页图：{detail['image']['path']} ({detail['image']['bytes']} bytes)")
    print("--- 解析文本 ---")
    print(detail["text"] if detail.get("text") else "（该页没有解析出文本）")
    return 0


def _parse_issues(values: list[str]) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []
    for raw in values:
        parts = raw.split(":", 2)
        kind = parts[0].strip()
        severity = parts[1].strip() if len(parts) > 1 and parts[1].strip() else "medium"
        note = parts[2].strip() if len(parts) > 2 else ""
        issues.append({"type": kind, "severity": severity, "note": note})
    return issues


def cmd_record(args: argparse.Namespace) -> int:
    from deeptutor.quality.review import append_record, page_catalog

    parse_cache_root, root = _paths(args)
    catalog = page_catalog(_kb_dir(args), args.source, parse_cache_root=parse_cache_root)
    if args.page > int(catalog["page_count"]):
        print(f"第 {args.page} 页超出范围（1–{catalog['page_count']}）", file=sys.stderr)
        return 2
    try:
        stored = append_record(
            root,
            args.kb,
            {
                "source_path": args.source,
                "page": args.page,
                "verdict": args.verdict,
                "issues": _parse_issues(args.issue or []),
                "note": args.note or "",
                "reviewer": args.reviewer,
                "parser_signature": catalog.get("parser_signature") or "",
                "source_digest": catalog.get("source_digest") or "",
            },
        )
    except ValueError as exc:
        print(f"记录被拒绝：{exc}", file=sys.stderr)
        return 2
    _print({"saved": stored["record"], "path": stored["path"]})
    return 0


def cmd_summary(args: argparse.Namespace) -> int:
    from deeptutor.quality.review import summary

    _, root = _paths(args)
    result = summary(
        root,
        args.kb,
        day=args.date or None,
        source_path=args.source or None,
    )
    _print(result)
    return 0


def cmd_plan(args: argparse.Namespace) -> int:
    from deeptutor.quality.review import reparse_plan

    _print(reparse_plan())
    return 0


def main(argv: list[str] | None = None) -> int:
    # Every selector lives on a shared parent parser: `catalog --kb X` reads
    # naturally, while argparse's global-only options would force
    # `--kb X catalog`, which nobody types twice.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--src",
        default=str(Path(__file__).resolve().parents[2] / "dt-src"),
        help="deeptutor 源码目录（默认仓库内 dt-src，便于部署前先验证）",
    )
    common.add_argument(
        "--home",
        default=str(Path(__file__).resolve().parents[1]),
        help="运行目录（DEEPTUTOR_HOME；默认本脚本所在安装根 deeptutor-home）",
    )
    common.add_argument("--library-root", default="", help="知识库根目录（默认管理员库）")
    common.add_argument("--kb", default="", help="知识库名")
    common.add_argument("--kb-dir", default="", help="直接给知识库目录（覆盖 --kb 解析）")
    common.add_argument("--source", default="", help="文档在 raw/ 下的相对路径")

    parser = argparse.ArgumentParser(description="导入质量抽查（T10）")
    sub = parser.add_subparsers(dest="command", required=True)

    catalog = sub.add_parser("catalog", parents=[common], help="整份文档的页清单与规则提示分布")
    catalog.add_argument("--json", action="store_true")
    catalog.set_defaults(func=cmd_catalog)

    sample = sub.add_parser("sample", parents=[common], help="随机 N 页 + 指定页")
    sample.add_argument("--count", type=int, default=5)
    sample.add_argument("--pages", default="")
    sample.add_argument("--seed", default="")
    sample.add_argument("--json", action="store_true")
    sample.set_defaults(func=cmd_sample)

    show = sub.add_parser("show", parents=[common], help="单页解析文本 + 规则提示（可渲染原页图）")
    show.add_argument("--page", type=int, required=True)
    show.add_argument("--image", default="", help="把原页 PNG 写到这个路径")
    show.add_argument("--json", action="store_true")
    show.set_defaults(func=cmd_show)

    record = sub.add_parser("record", parents=[common], help="追加一条人工判定")
    record.add_argument("--page", type=int, required=True)
    record.add_argument("--verdict", required=True, choices=["ok", "issue", "skipped"])
    record.add_argument(
        "--issue",
        action="append",
        default=[],
        metavar="TYPE[:SEVERITY[:NOTE]]",
        help="可重复；TYPE ∈ formula_lost/table_broken/caption_missing/page_offset/other",
    )
    record.add_argument("--note", default="")
    record.add_argument("--reviewer", default="cli")
    record.set_defaults(func=cmd_record)

    summary = sub.add_parser("summary", parents=[common], help="问题率与类型分布")
    summary.add_argument("--date", default="")
    summary.set_defaults(func=cmd_summary)

    plan = sub.add_parser("plan", parents=[common], help="逐页重解析的可用性")
    plan.set_defaults(func=cmd_plan)

    args = parser.parse_args(argv)
    args.src = Path(args.src)
    _bootstrap(args.src, Path(args.home) if args.home else None)
    if args.command != "plan" and not getattr(args, "kb_dir", ""):
        if not args.kb:
            parser.error("--kb 或 --kb-dir 必填")
        if not args.source:
            parser.error("--source 必填")
    return int(args.func(args) or 0)


if __name__ == "__main__":
    raise SystemExit(main())
