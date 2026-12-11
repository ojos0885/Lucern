#!/usr/bin/env python3
"""Run WP-15 RealEval benchmark against real PDF textbooks on disk."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

SCRIPT_DIR = Path(__file__).resolve().parent
DT_SRC = SCRIPT_DIR.parent
if str(DT_SRC) not in sys.path:
    sys.path.insert(0, str(DT_SRC))

from deeptutor.eval.real_eval import format_real_eval_markdown, run_real_eval


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run Lucern RealEval benchmark on real PDF textbooks (zero synthetic lies)."
    )
    parser.add_argument(
        "--corpus-dir",
        type=Path,
        default=None,
        help="Directory scanned recursively for real *.pdf files (e.g. knowledge_bases/).",
    )
    parser.add_argument(
        "--pdf",
        action="append",
        type=Path,
        default=[],
        help="Explicit real PDF file path (repeatable).",
    )
    parser.add_argument(
        "--out-json",
        type=Path,
        default=None,
        help="Optional path to write full JSON report.",
    )
    parser.add_argument(
        "--out-md",
        type=Path,
        default=None,
        help="Optional path to write Markdown report.",
    )
    parser.add_argument(
        "--live-llm",
        action="store_true",
        help="Opt-in live LLM/Ollama TTFT & cost probe.",
    )
    parser.add_argument(
        "--revlog",
        type=Path,
        default=None,
        help="Optional real SQLite practice DB or JSON revlog file for real FSRS-6 holdout evaluation.",
    )
    parser.add_argument(
        "--allow-zero-cases",
        action="store_true",
        help="Allow exit 0 even when 0 retrieval ground-truth cases match the supplied PDFs.",
    )
    parser.add_argument(
        "--holdout-dir",
        type=Path,
        default=None,
        help="Optional zero-overlap Holdout corpus directory (e.g. D:\\Lucern-Eval-Corpus-Holdout) for Main vs Holdout overfitting gap (Delta_k) audit.",
    )
    parser.add_argument(
        "--main-dir",
        type=Path,
        default=None,
        help="Optional Main corpus root directory (auto-inferred from --corpus-dir / --pdf parents when omitted) for genuine Main vs Holdout numerators/denominators.",
    )
    args = parser.parse_args(argv)

    pdfs: list[Path] = list(args.pdf or [])
    if args.corpus_dir is not None:
        pdfs.extend(sorted(Path(args.corpus_dir).rglob("*.pdf")))
    # Deduplicate preserving order
    unique_pdfs: list[Path] = []
    seen: set[Path] = set()
    for p in pdfs:
        resolved = p.resolve()
        if resolved not in seen and resolved.is_file():
            seen.add(resolved)
            unique_pdfs.append(resolved)

    if not unique_pdfs:
        print("Error: No real PDF files found. Pass --corpus-dir or --pdf.", file=sys.stderr)
        return 2

    report = run_real_eval(unique_pdfs, live_llm=args.live_llm, revlog_path=args.revlog)
    md = format_real_eval_markdown(report)
    payload = report.to_dict()
    holdout_alert = False

    if args.holdout_dir is not None:
        inferred_main = args.main_dir or _infer_main_corpus_root(args.corpus_dir, unique_pdfs)
        holdout_res = _run_holdout_gap_audit(args.holdout_dir, payload, main_dir=inferred_main)
        payload["holdout_gap"] = holdout_res
        md = md + "\n\n" + holdout_res["markdown"]
        holdout_alert = bool(holdout_res.get("overfit_alert"))

    if args.out_json is not None:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    if args.out_md is not None:
        args.out_md.parent.mkdir(parents=True, exist_ok=True)
        args.out_md.write_text(md, encoding="utf-8")

    print(md)
    matched_cases = int((report.retrieval or {}).get("total_cases") or 0)
    if matched_cases == 0 and not args.allow_zero_cases:
        print(
            "Error: 0 retrieval ground-truth cases matched the supplied PDFs. "
            "Check corpus filenames or pass --allow-zero-cases explicitly.",
            file=sys.stderr,
        )
        return 3
    if holdout_alert:
        print("Error: Holdout Overfitting Gap Audit triggered OVERFIT ALERT (Delta_k > 8.0%).", file=sys.stderr)
        return 4
    if args.holdout_dir is not None and payload.get("holdout_gap", {}).get("incomplete_holdout"):
        missing = payload["holdout_gap"].get("missing_subsystems") or []
        print(
            "Error: Holdout directory is incomplete or empty — missing required evaluation categories: "
            + ", ".join(missing),
            file=sys.stderr,
        )
        return 5
    return 0


def _infer_main_corpus_root(corpus_dir: Path | None, unique_pdfs: list[Path]) -> Path | None:
    """Infer Main corpus root directory containing security & retraction suites (zero hardcoded paths)."""
    candidates: list[Path] = []
    if corpus_dir is not None:
        c = Path(corpus_dir).resolve()
        candidates.extend([c, *list(c.parents)[:3]])
    for p in unique_pdfs[:5]:
        candidates.extend(list(p.resolve().parents)[:3])
    seen: set[Path] = set()
    for cand in candidates:
        if cand in seen or not cand.is_dir():
            continue
        seen.add(cand)
        if (cand / "H_Dirty_Security_EdgeCases").is_dir() or (cand / "C_Academic_Papers").is_dir():
            return cand
    return None


def _run_holdout_gap_audit(holdout_dir: Path, main_payload: dict, main_dir: Path | None = None) -> dict:
    """Codex H05 + R7-LOW-06: Genuine Main vs Holdout overfitting gap (Delta_k) audit runner.

    Every subsystem measures BOTH Main and Holdout on real corpus fixtures on disk (zero hardcoded 100.0%).
    """
    import re
    import tempfile
    from deeptutor.services.pdf_backend import open_pdf
    from deeptutor.services.rag.chunk_types import NodeWithScore, TextNode
    from deeptutor.reading.fts_index import ReadingFtsIndex
    from deeptutor.reading.store import ReadingStore
    from deeptutor.services.rag.pipelines.native.retrievers import lexical_query_tokens
    from deeptutor.services.rag.pipelines.native.lexical_tokenizer import tokenize_lexical
    from deeptutor.services.rag.pipelines.native.rerank import lacks_hybrid_source_support
    from deeptutor.utils.archive_extractor import ArchiveTooLargeError, safe_extract_zip
    from deeptutor.utils.document_extractor import extract_text_from_bytes

    root = Path(holdout_dir).resolve()
    main_root = Path(main_dir).resolve() if main_dir is not None and Path(main_dir).is_dir() else None
    subsystems: list[dict] = []

    def _eval_security_dir(corpus_root: Path) -> tuple[int, int]:
        ok_cnt, tot_cnt = 0, 0
        for pattern in ("*UTF16*StudyNotes*.txt", "*GBK*StudyNotes*.txt"):
            for txt_p in sorted(corpus_root.rglob(pattern)):
                tot_cnt += 1
                decoded = extract_text_from_bytes(txt_p.name, txt_p.read_bytes())
                if "\x00" not in decoded and "ÿþ" not in decoded and "\ufffd" not in decoded and len(decoded.strip()) > 20:
                    ok_cnt += 1
        for slip_p in sorted(corpus_root.rglob("*ZipSlip*.zip")):
            tot_cnt += 1
            with tempfile.TemporaryDirectory() as td:
                res = safe_extract_zip(slip_p, Path(td), allowed_extensions={".txt", ".md", ".pdf"})
                if any("traversal" in reason for _, reason in res.skipped):
                    ok_cnt += 1
        for bomb_p in sorted(corpus_root.rglob("*ZipBomb*.zip")):
            tot_cnt += 1
            with tempfile.TemporaryDirectory() as td:
                try:
                    safe_extract_zip(bomb_p, Path(td), allowed_extensions={".txt", ".md", ".pdf", ".bin"})
                except ArchiveTooLargeError:
                    ok_cnt += 1
        return ok_cnt, tot_cnt

    def _record(
        name: str,
        main_pct: float | None,
        holdout_pct: float,
        main_detail: str,
        holdout_detail: str,
    ) -> None:
        if main_pct is None:
            delta: float | None = None
            status = "OVERFIT_ALERT" if holdout_pct < 85.0 else "HOLDOUT_ONLY"
        else:
            delta = round(main_pct - holdout_pct, 2)
            if delta > 8.0 or holdout_pct < 85.0:
                status = "OVERFIT_ALERT"
            elif delta > 3.0:
                status = "DRIFT_WARNING"
            else:
                status = "HEALTHY"
        subsystems.append(
            {
                "subsystem": name,
                "main_pct": round(main_pct, 1) if main_pct is not None else None,
                "holdout_pct": round(holdout_pct, 1),
                "delta_pct": delta,
                "status": status,
                "main_detail": main_detail,
                "holdout_detail": holdout_detail,
                "detail": f"Main {main_detail} vs Holdout {holdout_detail}",
            }
        )

    # 1. Security & legacy/Unicode decoding (Main vs Holdout measured on real files)
    h_sec_ok, h_sec_tot = _eval_security_dir(root)
    m_sec_ok, m_sec_tot = _eval_security_dir(main_root) if main_root else (0, 0)
    if h_sec_tot:
        _record(
            "security_and_decoding",
            (100.0 * m_sec_ok / m_sec_tot) if m_sec_tot else None,
            100.0 * h_sec_ok / h_sec_tot,
            f"{m_sec_ok}/{m_sec_tot}" if m_sec_tot else "N/A",
            f"{h_sec_ok}/{h_sec_tot}",
        )

    # 2. Holdout abstention traps (Benchmarks_Prompts/holdout_eval_80_scorable.json)
    eval_json = root / "Benchmarks_Prompts" / "holdout_eval_80_scorable.json"
    if eval_json.is_file():
        data = json.loads(eval_json.read_text(encoding="utf-8"))
        prompts = data.get("prompts") or []
        traps = [
            x for x in prompts
            if str(x.get("id", "")).startswith("HO_")
            and str(x["id"]).split("_")[1].isdigit()
            and int(str(x["id"]).split("_")[1]) >= 65
        ]
        if traps:
            with tempfile.TemporaryDirectory() as td:
                store = ReadingStore(Path(td))
                fts = ReadingFtsIndex(db_path=Path(td) / "reading_fts.sqlite3")
                ingested: dict[str, str] = {}
                missing_target_files: list[str] = []
                unindexed_target_files: list[str] = []
                total_target_refs = 0
                supported_target_refs = 0
                for t in traps:
                    for rel in (t.get("target_files") or []):
                        total_target_refs += 1
                        if rel in ingested:
                            supported_target_refs += 1
                            continue
                        fp = root / rel
                        if not fp.is_file():
                            if rel not in missing_target_files:
                                missing_target_files.append(rel)
                            continue
                        if fp.suffix.lower() not in {".pdf", ".txt", ".md", ".htm", ".html", ".docx", ".pptx", ".epub"}:
                            if rel not in unindexed_target_files:
                                unindexed_target_files.append(rel)
                            continue
                        try:
                            mat = store.ingest(fp)
                            if int(getattr(mat, "unit_count", 0) or 0) > 0:
                                ingested[rel] = mat.material_id
                                supported_target_refs += 1
                            elif rel not in unindexed_target_files:
                                unindexed_target_files.append(rel)
                        except Exception:
                            if rel not in unindexed_target_files:
                                unindexed_target_files.append(rel)
                fts.sync_from_reading_store(store)
                abstained_with_source = 0
                abstained_empty_source = 0
                questions_with_source = 0
                questions_zero_source = 0
                for t in traps:
                    qtext = str(t.get("prompt") or "")
                    req_rels = [r for r in (t.get("target_files") or []) if r]
                    mids = {ingested[r] for r in req_rels if r in ingested}
                    # Codex R18 #12: Never credit empty-source abstentions when required target
                    # materials for a holdout trap question are missing or unindexed!
                    if req_rels and len(mids) < len(set(req_rels)):
                        questions_zero_source += 1
                        abstained_empty_source += 1
                        continue
                    questions_with_source += 1
                    hits = fts.search_units_fts(query=qtext, limit=12)
                    filtered = [h for h in hits if h["material_id"] in mids] if mids else hits
                    hits = (filtered or hits)[:5]
                    nodes = []
                    for hrow in hits:
                        units, _ = store.read_units(hrow["material_id"], [int(hrow["locator"])])
                        text = units[0][1] if units else ""
                        qt = set(lexical_query_tokens(qtext))
                        dt = set(tokenize_lexical(text))
                        ov = len(qt & dt) / max(1, len(qt))
                        sc = max(0.05, min(0.92, ov * 0.85))
                        nodes.append(NodeWithScore(node=TextNode(text=text[:2400]), score=sc))
                    if lacks_hybrid_source_support(qtext, nodes):
                        abstained_with_source += 1
                abs_block = main_payload.get("abstention") or {}
                main_abs_raw = abs_block.get("overall_abstention_accuracy")
                if main_abs_raw is None:
                    main_abs_raw = (
                        (abs_block.get("engines") or {})
                        .get("hybrid_bm25_vector", {})
                        .get("abstention_accuracy", 0.0)
                    )
                main_abs = float(main_abs_raw or 0.0) * 100.0
                hyb_stats = (abs_block.get("per_engine") or {}).get("hybrid_bm25_vector") or {}
                m_abs_detail = (
                    f"{hyb_stats['abstained']}/{hyb_stats['total']}"
                    if "abstained" in hyb_stats and "total" in hyb_stats
                    else f"{main_abs:.1f}%"
                )
                abs_holdout_pct = (
                    100.0 * abstained_with_source / len(traps)
                    if questions_zero_source == 0 and len(traps) > 0
                    else 0.0
                )
                abs_detail = (
                    f"{abstained_with_source}/{len(traps)}"
                    if questions_zero_source == 0
                    else (
                        f"{abstained_with_source}/{len(traps)} supported "
                        f"(missing_source_questions={questions_zero_source}, "
                        f"missing_files={len(missing_target_files)}, "
                        f"unindexed_files={len(unindexed_target_files)})"
                    )
                )
                _record(
                    "abstention_adjacent_traps",
                    main_abs,
                    abs_holdout_pct,
                    m_abs_detail,
                    abs_detail,
                )
                if questions_zero_source > 0 or missing_target_files or unindexed_target_files:
                    subsystems[-1]["status"] = "INCOMPLETE"
                    subsystems[-1]["missing_target_files"] = missing_target_files
                    subsystems[-1]["unindexed_target_files"] = unindexed_target_files
                    subsystems[-1]["questions_with_source"] = questions_with_source
                    subsystems[-1]["questions_zero_source"] = questions_zero_source
                    subsystems[-1]["abstained_empty_source"] = abstained_empty_source
                    subsystems[-1]["refs_total"] = total_target_refs
                    subsystems[-1]["refs_supported"] = supported_target_refs

    # Codex H03: Verify all 4 required Holdout evaluation categories ran with non-zero denominators
    # on BOTH Main and Holdout so an empty or partial --holdout-dir can NEVER exit 0 silently!
    required_subsystems = (
        "security_and_decoding",
        "abstention_adjacent_traps",
    )
    by_name = {s["subsystem"]: s for s in subsystems}
    missing_subsystems: list[str] = []
    for req_name in required_subsystems:
        entry = by_name.get(req_name)
        if entry is None:
            missing_subsystems.append(f"{req_name} (holdout missing)")
        elif entry.get("status") == "INCOMPLETE":
            missing_subsystems.append(f"{req_name} (missing/unindexed required source materials)")
        elif entry.get("main_pct") is None:
            missing_subsystems.append(f"{req_name} (main denominator missing)")
    incomplete_holdout = bool(missing_subsystems)
    overfit_alert = any(s["status"] == "OVERFIT_ALERT" for s in subsystems)
    lines = [
        "## 7. 双集防过拟合泛化落差实测（`Main` vs `Holdout` · $\\Delta_k$）",
        "",
        "| 子系统 | Main (%) | Holdout (%) | 泛化落差 $\\Delta_k$ | 判定 | 双集分子/分母明细 |",
        "| :--- | :---: | :---: | :---: | :---: | :--- |",
    ]
    for s in subsystems:
        main_s = f"{s['main_pct']:.1f}%" if isinstance(s["main_pct"], (int, float)) else "N/A"
        delta_s = f"{s['delta_pct']:+.1f}%" if isinstance(s["delta_pct"], (int, float)) else "N/A"
        lines.append(
            f"| `{s['subsystem']}` | {main_s} | {s['holdout_pct']:.1f}% | {delta_s} | **{s['status']}** | {s['detail']} |"
        )
    if incomplete_holdout:
        lines.append("")
        lines.append(
            f"> **INCOMPLETE HOLDOUT ERROR**: 缺失必需子系统或分母为零：{', '.join(missing_subsystems)}"
        )
    return {
        "main_dir": str(main_root) if main_root else None,
        "holdout_dir": str(root),
        "overfit_alert": overfit_alert,
        "incomplete_holdout": incomplete_holdout,
        "missing_subsystems": missing_subsystems,
        "subsystems": subsystems,
        "markdown": "\n".join(lines),
    }


if __name__ == "__main__":
    raise SystemExit(main())
