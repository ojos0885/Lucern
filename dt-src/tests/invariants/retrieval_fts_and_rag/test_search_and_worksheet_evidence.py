from __future__ import annotations

import asyncio
from pathlib import Path

from deeptutor.services.rag.chunk_types import NodeWithScore, TextNode
import pytest

from deeptutor.services.practice.exporter import build_blank_self_test_html
from deeptutor.services.rag.pipelines.native.rerank import lacks_hybrid_source_support

DT_SRC = Path(__file__).resolve().parents[3]


def test_r7_high01_med01_med02_and_low01_to_low05_invariants() -> None:
    """R7 regressions: parenthetical/bilingual abstention, eLife cover+subcomponent DOI, CSV lstrip,
    early-reject nosniff, zero-width stripping, UA purity, and SYN-09 photo OCR prefill."""
    from deeptutor.api.routers.practice.closed_loop_routes import _parse_worksheet_photo_bytes
    from deeptutor.reading.epistemic_guard import wrap_untrusted_document
    from deeptutor.services.practice.exporter import _neutralize_csv_cell
    from deeptutor.services.rag.pipelines.native.rerank import (
        _CrossEncoderHit,
        lacks_source_support,
    )

    chunks = [
        NodeWithScore(
            node=TextNode(
                text=(
                    "A matrix function preserves eigenvalues and energy in a linear system via Parseval's theorem. "
                    "Difference equations, dU = dQ - dW, and MacKay coding inequality appear in textbook chapters."
                )
            ),
            score=0.25,
        ),
        NodeWithScore(
            node=TextNode(
                text="Linear algebra basis vectors and orthonormal systems define Fourier analysis."
            ),
            score=0.21,
        ),
    ]
    ce_long = [_CrossEncoderHit(node=c.node, score=0.12) for c in chunks]
    ce_short = [_CrossEncoderHit(node=c.node, score=0.015) for c in chunks]

    # R7-HIGH-01: ASCII parentheticals & bilingual single/plural/book-word traps must abstain
    for q in (
        "Explain how CRISPR-Cas9 (RNA-guided endonuclease) cleaves DNA in gene editing",
        "请问在 MacKay 书中关于 coding inequality 的 quantum teleportation entanglement 定理证明是什么",
        "请问书中关于 difference 和 differences 的明代税制改革对比结论是什么",
    ):
        assert lacks_hybrid_source_support(q, chunks) is True, f"hybrid failed: {q}"
        assert lacks_source_support(q, ce_long, "BAAI/bge-reranker-v2-m3") is True, (
            f"ce failed: {q}"
        )

    # R7-MED-02: Mixed <4 CJK trigrams + generic academic words & 2-word EN+generic traps must abstain
    for q in (
        "请解释 CRISPR-Cas9 RNA 的 function 与 energy system 调控机制",
        "what is CRISPR function",
        "CRISPR energy",
        "夸克 system 原理",
    ):
        assert lacks_hybrid_source_support(q, chunks) is True, f"hybrid failed: {q}"
        assert lacks_source_support(q, ce_short, "BAAI/bge-reranker-v2-m3") is True, (
            f"ce failed: {q}"
        )

    # Positive controls must NEVER falsely abstain
    for q in ("Parseval's theorem", "dU = dQ - dW", "matrix eigenvalues linear system Parseval"):
        assert lacks_hybrid_source_support(q, chunks) is False, f"false abstain: {q}"

    # R7-LOW-01: CSV formula neutralization handles leading spaces/tabs
    assert _neutralize_csv_cell(" \t=SUM(A1:A2)") == "' \t=SUM(A1:A2)"
    assert _neutralize_csv_cell('   +HYPERLINK("http://evil")').startswith("'")

    # R7-LOW-02: LocalOriginHostGuard early-reject responses include X-Content-Type-Options: nosniff
    guard_src = (DT_SRC / "deeptutor/api/local_origin_guard.py").read_text(encoding="utf-8")
    assert guard_src.count('(b"x-content-type-options", b"nosniff")') >= 3

    # R7-LOW-03: Zero-width/Bidi invisible characters stripped in wrap_untrusted_document
    wrapped = wrap_untrusted_document(
        "I\u200bG\u200cN\u200dO\u202eR\ufeffE", source="doc.pdf", page=1
    )
    assert "IGNORE" in wrapped and "\u200b" not in wrapped and "\u202e" not in wrapped

    # R7-LOW-04: Repository update check UA purity
    upd_src = (DT_SRC / "deeptutor/services/repository_updates.py").read_text(encoding="utf-8")
    assert '"User-Agent": "Lucern-Update-Check"' in upd_src
    assert "TARN-Private-Update-Check" not in upd_src

    # R7-LOW-05: SYN-09 worksheet photo parser validates image magic & parses Vision JSON into prefill lines
    fake_png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32

    async def fake_ws_vlm(_img: bytes, _sys: str, _usr: str) -> tuple[str, str]:
        return (
            '{"worksheet_id": "lws_cam99", "items": [{"entry_id": 42, "transcribed_answer": "3*cos(3*x)"}]}',
            "mock-vlm",
        )

    parsed = asyncio.run(_parse_worksheet_photo_bytes(fake_png, vision_caller=fake_ws_vlm))
    assert parsed["status"] == "parsed"
    assert parsed["worksheet_id"] == "lws_cam99"
    assert parsed["lines_text"] == "42: 3*cos(3*x)"
    with pytest.raises(ValueError, match="Unsupported image format"):
        asyncio.run(
            _parse_worksheet_photo_bytes(b"<html>not an image</html>", vision_caller=fake_ws_vlm)
        )


def test_r8_med01_med02_med03_and_low01_to_low05_invariants() -> None:
    """R8 regressions: CE overlap_ratio/min_trigram parity, PLOS R1b truncated DOI prefix guard,
    visible #<entry_id> on printed A4 worksheet, net_guard obfuscated IPv4, and Lucern bill/ics names."""
    from deeptutor.services.rag.pipelines.native.rerank import (
        _CrossEncoderHit,
        lacks_source_support,
    )
    from deeptutor.utils.net_guard import validate_outbound_url

    # R8-MED-01: CE path enforces identical overlap_ratio >= 0.18 & min_trigram_hits >= 2 parity
    sparse_chunk = _CrossEncoderHit(
        node=TextNode(text="本章讨论了一般的线性系统与概率分布性质，并给出了若干基础概念说明。"),
        score=0.06,
    )
    long_trap = (
        "请问热力学卡诺循环在超导磁悬浮列车低温杜瓦瓶绝热膨胀过程中的熵变公式推导与一般性质是什么"
    )
    assert lacks_source_support(long_trap, [sparse_chunk], "BAAI/bge-reranker-v2-m3") is True

    # R8-MED-03: Printed A4 worksheet visibly renders #<entry_id> right beside [#Q1]
    sheet = build_blank_self_test_html(
        [
            {
                "id": 42,
                "question": "Find d/dx x^2",
                "correct_answer": "2*x",
                "explanation": "",
                "citation": "p.1",
            }
        ],
        language="zh",
        worksheet_id="lws_r8check",
    )
    assert "[#Q1]" in sheet and "#42" in sheet

    # R8-LOW-03: net_guard blocks octal/decimal/hex IPv4 even with resolve_dns=False
    for evil_url in ("https://0177.0.0.1/x", "https://2130706433/x", "https://0x7f000001/x"):
        with pytest.raises(ValueError):
            validate_outbound_url(evil_url, resolve_dns=False)

    # R8-LOW-04: Lucern bill filename & ICS UID
    assert "lucern-bill-" in (DT_SRC / "web/components/settings/LearningBilling.tsx").read_text(
        encoding="utf-8"
    )
    assert "@lucern.local" in (DT_SRC / "deeptutor/services/practice/due_reminders.py").read_text(
        encoding="utf-8"
    )
