"""1,000-page STEM textbook indexing & retrieval stress benchmark.

Exercises Lucern's real DocumentHub IR + DocumentFtsIndex (FTS5) + VectorSlab
(`index_native_vectors` with 512-chunk memory_governor sweeps) +
DocumentRetrievalRouter using an isolated in-process deterministic embedder
(0 external API calls).

Asserts:
- Peak RSS <= 1.8 GB (1843.2 MB)
- Query P95 latency <= 400 ms
- Exact [p.N] page hit rate >= 92%
- +/-1 page hit rate >= 98%
"""

from __future__ import annotations

import argparse
import asyncio
from dataclasses import dataclass
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
from typing import Any

import numpy as np
import psutil

DT_SRC = Path(__file__).resolve().parents[1]
if str(DT_SRC) not in sys.path:
    sys.path.insert(0, str(DT_SRC))


class _DeterministicStemEmbedder:
    """In-process 128-dim deterministic L2-normalized embedder for offline stress bench."""

    dim = 128

    def supports_multimodal_contents(self) -> bool:
        return False

    def _encode_one(self, text: str) -> list[float]:
        vec = np.zeros(self.dim, dtype=np.float32)
        tokens = [tok.lower() for tok in text.split() if tok]
        if not tokens:
            vec[0] = 1.0
            return vec.tolist()
        for tok in tokens[:256]:
            digest = hashlib.blake2b(tok.encode("utf-8", errors="ignore"), digest_size=8).digest()
            bucket = int.from_bytes(digest[:4], "little") % self.dim
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            vec[bucket] += sign
        norm = float(np.linalg.norm(vec))
        if norm <= 0.0 or not math.isfinite(norm):
            vec[0] = 1.0
            return vec.tolist()
        return (vec / norm).tolist()

    async def embed(self, texts: list[str], input_type: str = "search_document") -> list[list[float]]:
        _ = input_type
        return [self._encode_one(t) for t in texts]


@dataclass
class _StubBindingConfig:
    dim: int = 128
    provider: str = "bench_local"
    model: str = "bench-deterministic-128"


def _build_synthetic_stem_pages(num_pages: int) -> tuple[tuple[str, ...], list[tuple[int, str]]]:
    """Generate two-column STEM textbook pages (~1.75 KB/page -> ~2 chunks/page)."""
    topics = (
        "Eigenvalue Spectral Contraction",
        "Fourier Plancherel Parseval Identity",
        "Lagrange Multiplier KKT Dual",
        "Navier Stokes Reynolds Flux",
        "Gauss Divergence Flux Integral",
        "Bayesian Posterior Conjugate Prior",
        "Hamiltonian Symplectic Manifold",
        "Cauchy Residue Contour Theorem",
    )
    filler_col_a = (
        "Left-column derivation assumes Lipschitz continuity over compact domains, "
        "preserving bounded variation across piecewise smooth boundary partitions. "
    ) * 5
    filler_col_b = (
        "Right-column corollary verifies asymptotic stability under perturbation norms "
        "with second-order remainder bounds and uniform convergence guarantees. "
    ) * 5

    units: list[str] = []
    probes: list[tuple[int, str]] = []
    for page_num in range(1, num_pages + 1):
        topic = topics[(page_num - 1) % len(topics)]
        marker = f"Theorem_{page_num:04d} LemmaAlpha_{page_num:04d}"
        page_text = (
            f"[p.{page_num}] Chapter {(page_num - 1) // 50 + 1} · {topic}\n"
            f"### {marker}: Canonical Form {page_num:04d}\n"
            f"[Column 1] Let $x \\in \\mathbb{{R}}^{{n}}$ satisfy $\\|A_{{{page_num}}} x\\|_2 \\le \\lambda_{{{page_num}}} \\|x\\|_2$ "
            f"under {topic} ({marker}). {filler_col_a}\n"
            f"[Column 2] Proof step ({marker}): integrating along $\\Gamma_{{{page_num}}}$ yields "
            f"$\\oint_{{\\Gamma_{{{page_num}}}}} f_{{{page_num}}}(z)\\,dz = 2\\pi i \\,\\mathrm{{Res}}_{{{page_num}}}$. {filler_col_b}"
        )
        units.append(page_text)
        probes.append((page_num, f"{topic} Theorem_{page_num:04d} LemmaAlpha_{page_num:04d}"))
    return tuple(units), probes


def _build_pdf_pages_and_probes(pdf_path: Path, max_pages: int | None = None) -> tuple[tuple[str, ...], list[tuple[int, str]]]:
    from deeptutor.reading.extract import extract_material

    extraction = extract_material(pdf_path)
    units = extraction.units[:max_pages] if max_pages else extraction.units
    probes: list[tuple[int, str]] = []
    for idx, text in enumerate(units, start=1):
        words = [w for w in str(text or "").split() if len(w) >= 4][:8]
        if words:
            probes.append((idx, " ".join(words)))
    return units, probes


def _sample_peak_rss_mb(proc: psutil.Process, current_peak_mb: float) -> float:
    mem = proc.memory_info()
    rss_mb = float(mem.rss) / (1024.0 * 1024.0)
    peak_wset = getattr(mem, "peak_wset", 0) or 0
    peak_mb = float(peak_wset) / (1024.0 * 1024.0) if peak_wset > 0 else rss_mb
    return max(current_peak_mb, rss_mb, peak_mb)


async def run_benchmark(
    *,
    num_pages: int,
    num_probes: int,
    pdf_path: Path | None,
) -> dict[str, Any]:
    from deeptutor.multi_user import paths as multi_paths
    from deeptutor.reading.extract import Extraction
    from deeptutor.reading.models import OutlineEntry
    from deeptutor.services.doc_hub.catalog import DocumentHub
    from deeptutor.services.path_service import PathService
    from deeptutor.services.rag import vector_retrieval as vr_mod
    from deeptutor.services.rag.doc_fts import DocumentFtsIndex
    from deeptutor.services.rag.document_primitives import RetrievalScope, TurnRetrievalBudget
    from deeptutor.services.rag.document_router import DocumentRetrievalRouter
    from deeptutor.services.rag.memory_governor import governor as memory_governor

    proc = psutil.Process()
    peak_rss_mb = _sample_peak_rss_mb(proc, 0.0)

    tmp_home = Path(tempfile.mkdtemp(prefix="lucern_pdf_bench_"))
    orig_env_home = os.environ.get("DEEPTUTOR_HOME")
    orig_env_data = os.environ.get("DEEPTUTOR_DATA_DIR")
    orig_binding = vr_mod._binding
    orig_get_client = None
    embed_client_mod = None
    try:
        from deeptutor.services.embedding import client as emb_mod

        embed_client_mod = emb_mod
        orig_get_client = emb_mod.get_embedding_client

        data_dir = tmp_home / "data"
        os.environ["DEEPTUTOR_HOME"] = str(tmp_home)
        os.environ["DEEPTUTOR_DATA_DIR"] = str(data_dir)
        PathService.reset_instance()
        multi_paths._path_services.clear()
        vr_mod.clear_vector_binding_cache()

        if pdf_path is not None:
            units, all_probes = _build_pdf_pages_and_probes(pdf_path, max_pages=num_pages)
            title = pdf_path.stem
        else:
            units, all_probes = _build_synthetic_stem_pages(num_pages)
            title = f"Synthetic STEM Textbook ({num_pages}p)"

        actual_pages = len(units)
        outline = tuple(
            OutlineEntry(locator=p, title=f"Chapter {(p - 1) // 25 + 1}", level=1)
            for p in range(1, actual_pages + 1, 25)
        )
        extraction = Extraction(
            units=units,
            unit="page",
            extractor="bench_large_textbook",
            has_raw_view=True,
            title=title,
            outline=outline,
            render_mode="pdf",
        )

        kb_id = "bench_kb"
        kb_dir = PathService().get_knowledge_bases_root() / kb_id
        kb_dir.mkdir(parents=True, exist_ok=True)
        hub = DocumentHub.for_kb(kb_dir)

        dummy_pdf = tmp_home / "synthetic_textbook.pdf"
        dummy_pdf.write_bytes(f"%PDF-1.4\n% {title} pages={actual_pages}\n".encode("utf-8"))

        t_idx0 = time.perf_counter()
        doc_id = await asyncio.to_thread(hub.register, dummy_pdf, extraction=extraction)
        await asyncio.to_thread(hub.mount_kb, doc_id, kb_id)

        embedder = _DeterministicStemEmbedder()
        stub_cfg = _StubBindingConfig()
        vr_mod._binding = lambda _hub, _kb, *, write: ("bench-sig-128", stub_cfg)
        embed_client_mod.get_embedding_client = lambda _cfg=None: embedder

        sweep_calls = 0
        orig_sweep = memory_governor.sweep

        def _counting_sweep(*args, **kwargs):
            nonlocal sweep_calls
            sweep_calls += 1
            return orig_sweep(*args, **kwargs)

        memory_governor.sweep = _counting_sweep
        try:
            vec_res = await vr_mod.index_native_vectors(
                hub,
                kb_id=kb_id,
                doc_id=doc_id,
                chunks=hub.iter_chunks(doc_id),
            )
        finally:
            memory_governor.sweep = orig_sweep

        index_elapsed_ms = (time.perf_counter() - t_idx0) * 1000.0
        peak_rss_mb = _sample_peak_rss_mb(proc, peak_rss_mb)

        # Select evenly spaced probes across the textbook.
        if not all_probes:
            raise RuntimeError("No probes could be constructed from textbook units.")
        step = max(1, len(all_probes) // max(1, num_probes))
        selected_probes = all_probes[::step][:num_probes]
        if len(selected_probes) < num_probes:
            for item in all_probes:
                if item not in selected_probes:
                    selected_probes.append(item)
                if len(selected_probes) >= num_probes:
                    break

        fts_ro = DocumentFtsIndex(hub.reading_dir / "doc_fts.sqlite3", read_only=True)
        router = DocumentRetrievalRouter(
            hub,
            fts_ro,
            vector_search=vr_mod.search_native_vectors_async,
            plan_windows=None,
            cache_summaries=False,
        )
        scope = RetrievalScope(
            kb_ids=frozenset({kb_id}),
            allowed_doc_ids=None,
            document_keys=None,
            page_window=None,
            embedding_ready=True,
            mode_hint="auto",
            top_k=5,
            published_doc_ids=frozenset({doc_id}),
        )

        latencies_ms: list[float] = []
        exact_hits = 0
        within_1_hits = 0
        for target_page, query in selected_probes:
            q_t0 = time.perf_counter()
            bundle = await router.retrieve(scope, query, TurnRetrievalBudget())
            q_ms = (time.perf_counter() - q_t0) * 1000.0
            latencies_ms.append(q_ms)
            locators = [int(s.get("locator") or 0) for s in bundle.sources if s.get("locator")]
            if target_page in locators[:3]:
                exact_hits += 1
            if any(abs(loc - target_page) <= 1 for loc in locators[:3]):
                within_1_hits += 1

        peak_rss_mb = _sample_peak_rss_mb(proc, peak_rss_mb)
        sorted_lat = sorted(latencies_ms)
        p95_idx = max(0, math.ceil(0.95 * len(sorted_lat)) - 1)
        p95_ms = sorted_lat[p95_idx] if sorted_lat else 0.0
        mean_ms = sum(sorted_lat) / len(sorted_lat) if sorted_lat else 0.0
        total_probes = len(selected_probes)

        return {
            "pages": actual_pages,
            "probes": total_probes,
            "embedded_chunks": int(vec_res.get("embedded") or 0),
            "reused_chunks": int(vec_res.get("reused") or 0),
            "memory_governor_sweeps": sweep_calls,
            "index_elapsed_ms": round(index_elapsed_ms, 2),
            "peak_rss_mb": round(peak_rss_mb, 2),
            "query_mean_ms": round(mean_ms, 2),
            "query_p95_ms": round(p95_ms, 2),
            "exact_page_hits": exact_hits,
            "exact_page_hit_rate": round(exact_hits / max(1, total_probes), 4),
            "within_1_page_hits": within_1_hits,
            "within_1_page_hit_rate": round(within_1_hits / max(1, total_probes), 4),
        }
    finally:
        vr_mod._binding = orig_binding
        if embed_client_mod is not None and orig_get_client is not None:
            embed_client_mod.get_embedding_client = orig_get_client
        if orig_env_home is None:
            os.environ.pop("DEEPTUTOR_HOME", None)
        else:
            os.environ["DEEPTUTOR_HOME"] = orig_env_home
        if orig_env_data is None:
            os.environ.pop("DEEPTUTOR_DATA_DIR", None)
        else:
            os.environ["DEEPTUTOR_DATA_DIR"] = orig_env_data
        PathService.reset_instance()
        shutil.rmtree(tmp_home, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Benchmark large textbook PDF indexing & retrieval.")
    parser.add_argument("--pages", type=int, default=1000)
    parser.add_argument("--probes", type=int, default=50)
    parser.add_argument("--pdf", type=str, default="")
    parser.add_argument("--max-rss-mb", type=float, default=1843.2)
    parser.add_argument("--max-p95-ms", type=float, default=400.0)
    parser.add_argument("--min-exact-hit", type=float, default=0.92)
    parser.add_argument("--min-within1-hit", type=float, default=0.98)
    parser.add_argument("--report-only", action="store_true")
    args = parser.parse_args()

    pdf_path = Path(args.pdf).resolve() if args.pdf else None
    if pdf_path is not None and not pdf_path.is_file():
        print(json.dumps({"error": f"PDF not found: {pdf_path}"}))
        return 2

    metrics = asyncio.run(
        run_benchmark(
            num_pages=max(1, int(args.pages)),
            num_probes=max(1, int(args.probes)),
            pdf_path=pdf_path,
        )
    )
    checks = {
        "peak_rss_ok": metrics["peak_rss_mb"] <= args.max_rss_mb,
        "query_p95_ok": metrics["query_p95_ms"] <= args.max_p95_ms,
        "exact_hit_ok": metrics["exact_page_hit_rate"] >= args.min_exact_hit,
        "within_1_hit_ok": metrics["within_1_page_hit_rate"] >= args.min_within1_hit,
    }
    report = {
        "metrics": metrics,
        "thresholds": {
            "max_rss_mb": args.max_rss_mb,
            "max_p95_ms": args.max_p95_ms,
            "min_exact_hit": args.min_exact_hit,
            "min_within1_hit": args.min_within1_hit,
        },
        "checks": checks,
        "passed": all(checks.values()),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.report_only:
        return 0
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
